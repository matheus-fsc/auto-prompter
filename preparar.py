#!/usr/bin/env python3
"""Importa o roteiro para o Auto Prompter (gera dados/roteiro.json e dados/slides/).

Dois formatos de entrada:

1) PDF Beamer com notas na metade direita (\\setbeameroption{show notes on second screen=right}):
       python3 preparar.py pdf roteiro.pdf
   Cada página vira um slide: a metade esquerda é a imagem do slide e a metade direita a fala.
   Se a nota tiver um cabeçalho "TÍTULO (Parte) | FALA (~40 s)", o título, a parte e o tempo
   previsto vêm dele; senão o tempo é estimado pelo número de palavras.

2) Texto simples (Markdown leve):
       python3 preparar.py texto roteiro.md [--slides slides.pdf]
   Formato:
       # Título da apresentação
       ## Nome da parte              (opcional; vale para os slides seguintes)
       ### Título do slide | 40s     (o tempo é opcional)
       Texto da fala, em um ou mais parágrafos.
   Com --slides, a página N do PDF vira a imagem do slide N.
"""
import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DADOS  # noqa: E402  (AUTOPROMPTER_DADOS muda a pasta)

ALTURA_SLIDE = 1080
CABECALHO = re.compile(r"^(?P<titulo>.*?)\s*\|\s*FALA\s*\(\s*[~∼]?\s*(?P<s>\d+)\s*s\s*\)", re.I)
PALAVRAS_POR_SEG = 2.8


def rodar(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"erro rodando {cmd[0]}: {r.stderr.strip()[:300]}")
    return r.stdout


def limpar(t):
    return (t.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff").replace("∼", "~")
            .replace("­", ""))


def paragrafos(linhas):
    """Junta linhas quebradas pelo PDF em parágrafos."""
    linhas = [l.strip() for l in linhas if l.strip()]
    if not linhas:
        return []
    larg = max(len(l) for l in linhas)
    out, cur = [], []
    for l in linhas:
        cur.append(l)
        if len(l) < 0.82 * larg and l[-1] in ".?!:":
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return [re.sub(r"(\w)- (\w)", r"\1\2", p) for p in out]


def linhas_pdf(pdf, pagina, x0, alt):
    """Linhas de texto da metade direita da página, em ordem de leitura, com a posição y."""
    xml = rodar(["pdftotext", "-bbox-layout", "-f", str(pagina), "-l", str(pagina), "-x", str(round(x0)),
                 "-y", "0", "-W", str(round(x0)), "-H", str(round(alt)), "-r", "72", str(pdf), "-"])
    out = []
    for m in re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)"[^>]*>(.*?)</line>', xml, re.S):
        palavras = re.findall(r"<word[^>]*>(.*?)</word>", m.group(3), re.S)
        texto = limpar(html.unescape(" ".join(palavras))).strip()
        # com -bbox-layout o pdftotext ignora o recorte: filtra a metade direita pela posição x
        if texto and float(m.group(1)) >= x0 - 1:
            out.append((float(m.group(2)), float(m.group(1)), texto))
    out.sort(key=lambda x: (round(x[0]), x[1]))
    return [(y, tx) for y, _, tx in out]


def info_pdf(pdf):
    txt = rodar(["pdfinfo", str(pdf)])
    paginas = int(re.search(r"Pages:\s+(\d+)", txt).group(1))
    w, h = map(float, re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", txt).groups())
    titulo = re.search(r"Title:\s+(.+)", txt)
    return paginas, w, h, (titulo.group(1).strip() if titulo else "")


def renderizar(pdf, pagina, destino, x0, larg_pt, alt_pt):
    """Renderiza um recorte da página com altura ALTURA_SLIDE px."""
    dpi = ALTURA_SLIDE / alt_pt * 72
    largura_px = round(larg_pt * dpi / 72)
    base = destino.with_suffix("")
    rodar(["pdftoppm", "-png", "-singlefile", "-r", f"{dpi:.2f}", "-f", str(pagina), "-l", str(pagina),
           "-x", str(round(x0 * dpi / 72)), "-y", "0", "-W", str(largura_px), "-H", str(ALTURA_SLIDE),
           str(pdf), str(base)])


def glossario(slides, n=40):
    """Termos técnicos do roteiro (siglas, palavras com dígitos/maiúsculas no meio, nomes próprios
    repetidos). Vai como contexto para o Whisper escrever certo, sem adivinhar o texto."""
    texto = " ".join(p for s in slides for p in s["paras"])
    c = Counter()
    for frase in re.split(r"(?<=[.!?:])\s+", texto):
        toks = re.findall(r"[A-Za-zÀ-ÿ0-9][\wÀ-ÿ\-]*", frase)
        for i, t in enumerate(toks):
            if re.search(r"[A-Z].*[A-Z]|\d", t) and re.search(r"[A-Za-zÀ-ÿ]", t) and len(t) > 1:
                c[t] += 3                      # siglas e termos com dígitos: GPU, bfloat16
            elif i > 0 and t[0].isupper() and len(t) > 3:
                c[t] += 1                      # nome próprio no meio da frase
    return [t for t, k in c.most_common(n) if k >= 2]


def de_pdf_beamer(pdf, saida_slides):
    paginas, w, h, titulo = info_pdf(pdf)
    metade = w / 2
    slides, partes_vistas = [], {}
    for n in range(1, paginas + 1):
        linhas = linhas_pdf(pdf, n, metade, h)
        idx = next((i for i, (_, l) in enumerate(linhas) if CABECALHO.search(l)), None)
        if idx is not None:
            m = CABECALHO.search(linhas[idx][1])
            y_cab = linhas[idx][0]
            # só o que está abaixo do cabeçalho: evita a miniatura do slide no topo da nota
            tit, secs = m.group("titulo").strip(), int(m.group("s"))
            corpo = [l for y, l in linhas if y > y_cab + 1]
        else:
            tit, secs, corpo = f"Slide {n}", None, [l for _, l in linhas]
        paras = paragrafos(corpo)
        if not paras:
            continue
        mp = re.search(r"\(([^)]+)\)", tit)
        parte = mp.group(1).strip() if mp else tit.strip()
        if mp:
            partes_vistas.setdefault(parte.casefold(), parte)
        palavras = sum(len(p.split()) for p in paras)
        img = saida_slides / f"s-{n:02d}.png"
        renderizar(pdf, n, img, 0, metade, h)
        slides.append({"page": n, "title": tit, "parte": parte,
                       "secs": secs or round(palavras / PALAVRAS_POR_SEG),
                       "paras": paras, "imagem": f"slides/{img.name}"})
    # "FUNDAMENTOS" e "Fundamentos" são a mesma parte: usa a grafia vista entre parênteses
    for s in slides:
        s["parte"] = partes_vistas.get(s["parte"].casefold(), s["parte"].title() if s["parte"].isupper() else s["parte"])
    return titulo or pdf.stem, slides


def de_texto(arq, pdf_slides, saida_slides):
    titulo, parte, slides, cur = arq.stem, "Roteiro", [], None
    for linha in arq.read_text(encoding="utf-8").splitlines():
        if linha.startswith("### "):
            cab = linha[4:]
            m = re.search(r"\|\s*(\d+)\s*s\s*$", cab)
            cur = {"page": len(slides) + 1, "title": cab[:m.start()].strip() if m else cab.strip(),
                   "parte": parte, "secs": int(m.group(1)) if m else None, "linhas": []}
            slides.append(cur)
        elif linha.startswith("## "):
            parte = linha[3:].strip()
        elif linha.startswith("# "):
            titulo = linha[2:].strip()
        elif cur is not None:
            cur["linhas"].append(linha)
    if pdf_slides:
        paginas, w, h, _ = info_pdf(pdf_slides)
    for s in slides:
        blocos = re.split(r"\n\s*\n", "\n".join(s.pop("linhas")).strip())
        s["paras"] = [" ".join(b.split()) for b in blocos if b.strip()]
        s["secs"] = s["secs"] or round(sum(len(p.split()) for p in s["paras"]) / PALAVRAS_POR_SEG)
        if pdf_slides and s["page"] <= paginas:
            img = saida_slides / f"s-{s['page']:02d}.png"
            renderizar(pdf_slides, s["page"], img, 0, w, h)
            s["imagem"] = f"slides/{img.name}"
    return titulo, [s for s in slides if s["paras"]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="formato", required=True)
    p1 = sub.add_parser("pdf", help="PDF Beamer com notas na metade direita")
    p1.add_argument("arquivo", type=Path)
    p2 = sub.add_parser("texto", help="roteiro em texto (Markdown leve)")
    p2.add_argument("arquivo", type=Path)
    p2.add_argument("--slides", type=Path, help="PDF com as imagens dos slides (opcional)")
    args = ap.parse_args()

    if args.formato == "pdf" or args.slides:   # roteiro em texto puro não precisa do poppler
        for prog in ("pdftotext", "pdftoppm", "pdfinfo"):
            if not shutil.which(prog):
                sys.exit(f"{prog} não encontrado: instale o poppler (rode o install.sh)")
    slides_dir = DADOS / "slides"
    if slides_dir.exists():
        shutil.rmtree(slides_dir)
    slides_dir.mkdir(parents=True)

    if args.formato == "pdf":
        titulo, slides = de_pdf_beamer(args.arquivo, slides_dir)
    else:
        titulo, slides = de_texto(args.arquivo, args.slides, slides_dir)
    if not slides:
        sys.exit("nenhuma fala encontrada no arquivo")

    dados = {"titulo": titulo, "glossario": glossario(slides), "slides": slides}
    (DADOS / "roteiro.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    partes = list(dict.fromkeys(s["parte"] for s in slides))
    total = sum(s["secs"] for s in slides)
    print(f"{titulo}: {len(slides)} slides, {sum(len(p.split()) for s in slides for p in s['paras'])} palavras, "
          f"~{total // 60} min {total % 60} s")
    for pt in partes:
        ss = [s for s in slides if s["parte"] == pt]
        print(f"  {pt}: slides {ss[0]['page']} a {ss[-1]['page']} (~{sum(s['secs'] for s in ss)} s)")
    print(f"glossário: {', '.join(dados['glossario'][:15])}...")
    print(f"salvo em {DADOS / 'roteiro.json'}")


if __name__ == "__main__":
    main()
