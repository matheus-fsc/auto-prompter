#!/usr/bin/env python3
"""Pacotes de pedaços: para gravar um vídeo em grupo, cada pessoa na sua máquina.

Cada um grava as suas partes do MESMO roteiro. Depois:
  1. exportar: gera um .zip com os pedaços gravados e o pecas.json deles;
  2. enviar:   se a pessoa usa a GPU de outra (whisper_remoto), manda o .zip para ela pelo
               mesmo endereço e token, em partes de 32 MB (o túnel gratuito da Cloudflare
               aceita no máximo 100 MB por requisição);
  3. importar: quem monta o vídeo põe os pedaços do pacote na própria linha do tempo. O
               "ver tudo" e o exportar passam a incluir as partes do outro.

Uso pelo terminal (a interface chama as mesmas funções pelo servidor.py):
    python3 pacote.py exportar [--slides 2,3,11]
    python3 pacote.py enviar <pacote.zip>
    python3 pacote.py importar <pacote.zip>

O pacote só é aceito se o roteiro tiver o mesmo número de palavras: os pedaços guardam
índices de palavra (w0, w1), que só fazem sentido no mesmo texto.
"""
import json
import re
import shutil
import socket
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from config import DESCARTE, TRECHOS, VIDEOS  # noqa: E402

PECA_RE = re.compile(r"slide-(\d+)_p(\d+)(\.\w+)$")
PACOTES = VIDEOS / "pacotes"       # os que eu exportei
RECEBIDOS = VIDEOS / "recebidos"   # os que chegaram de outra pessoa
PARTE_MB = 32


def assinatura():
    """Identifica o roteiro: título e total de palavras (a numeração global dos pedaços)."""
    r = config.roteiro()
    total = sum(len(p.split()) for s in r["slides"] for p in s["paras"])
    return {"titulo": r.get("titulo", ""), "palavras": total,
            "partes": {str(s["page"]): s.get("parte", "") for s in r["slides"]}}


def ler_meta():
    try:
        return json.loads((TRECHOS / "pecas.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def exportar(slides=None):
    """Zip com os pedaços dos slides pedidos (padrão: todos os que têm pedaço gravado)."""
    meta = ler_meta()
    arqs = sorted(f for f in TRECHOS.glob("slide-*_p*.*") if PECA_RE.match(f.name)) if TRECHOS.is_dir() else []
    if slides:
        arqs = [f for f in arqs if int(PECA_RE.match(f.name).group(1)) in set(slides)]
    if not arqs:
        return {"ok": False, "erro": "nenhum pedaço gravado para exportar"}
    pags = sorted({int(PECA_RE.match(f.name).group(1)) for f in arqs})
    sig = assinatura()
    partes = sorted({sig["partes"].get(str(p), "") for p in pags})
    PACOTES.mkdir(parents=True, exist_ok=True)
    quem = re.sub(r"[^\w-]+", "_", socket.gethostname())[:20] or "pc"
    destino = PACOTES / f"pacote_{quem}_{time.strftime('%Y%m%d-%H%M%S')}.zip"
    manifesto = {"roteiro": sig["titulo"], "palavras": sig["palavras"], "slides": pags, "partes": partes,
                 "maquina": socket.gethostname(), "criado": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "pecas": {f.name: meta.get(f.name, {}) for f in arqs}}
    # vídeo já é comprimido: ZIP_STORED economiza tempo sem perder tamanho
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_STORED) as z:
        z.writestr("manifesto.json", json.dumps(manifesto, ensure_ascii=False, indent=1))
        for f in arqs:
            z.write(f, f"trechos/{f.name}")
    return {"ok": True, "arquivo": str(destino), "mb": round(destino.stat().st_size / 2**20, 1),
            "slides": pags, "partes": partes, "pedacos": len(arqs)}


def importar(caminho):
    """Põe os pedaços do pacote na linha do tempo. Os pedaços que eu já tinha nos MESMOS
    slides vão para descartados/ (nada é apagado); os outros slides ficam como estão."""
    caminho = Path(caminho)
    with zipfile.ZipFile(caminho) as z:
        man = json.loads(z.read("manifesto.json"))
        sig = assinatura()
        if man["palavras"] != sig["palavras"]:
            return {"ok": False, "erro": f"o pacote é de outro roteiro ({man['roteiro']}, {man['palavras']} palavras; "
                                         f"o seu tem {sig['palavras']}). Importem o mesmo roteiro.md nas duas máquinas."}
        nomes = [n for n in z.namelist() if n.startswith("trechos/") and PECA_RE.match(Path(n).name)]
        TRECHOS.mkdir(parents=True, exist_ok=True)
        DESCARTE.mkdir(parents=True, exist_ok=True)
        meta = ler_meta()
        trocados = 0
        for page in man["slides"]:
            for velho in TRECHOS.glob(f"slide-{page:02d}_p*.*"):
                alvo, k = DESCARTE / velho.name, 1
                while alvo.exists():
                    alvo = DESCARTE / f"{velho.stem}~{k}{velho.suffix}"
                    k += 1
                shutil.move(velho, alvo)
                meta.pop(velho.name, None)
                trocados += 1
        for n in nomes:
            nome = Path(n).name
            with z.open(n) as src, open(TRECHOS / nome, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            meta[nome] = man["pecas"].get(nome, {})
        (TRECHOS / "pecas.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "slides": man["slides"], "partes": man.get("partes", []), "pedacos": len(nomes),
            "substituidos": trocados, "de": man.get("maquina", "")}


def enviar(caminho, progresso=None):
    """Manda o pacote para quem empresta a GPU (mesmo endereço e token do whisper_remoto)."""
    url, tok = config.CFG.get("whisper_remoto"), config.CFG.get("whisper_token")
    if not url or not tok:
        return {"ok": False, "erro": "sem GPU remota configurada (whisper_remoto e whisper_token)"}
    caminho = Path(caminho)
    total = caminho.stat().st_size
    n = max(1, -(-total // (PARTE_MB * 2**20)))
    with open(caminho, "rb") as f:
        for i in range(n):
            bloco = f.read(PARTE_MB * 2**20)
            q = urllib.parse.urlencode({"nome": caminho.name, "i": i, "n": n})
            req = urllib.request.Request(f"{url.rstrip('/')}/pacote?{q}", data=bloco, method="POST",
                                         headers={"Authorization": f"Bearer {tok}",
                                                  "Content-Type": "application/octet-stream"})
            for tentativa in range(3):
                try:
                    with urllib.request.urlopen(req, timeout=300) as r:
                        resp = json.loads(r.read())
                    break
                except OSError as e:
                    if tentativa == 2:
                        return {"ok": False, "erro": f"falhou na parte {i + 1} de {n}: {e}"}
                    time.sleep(2)
            if progresso:
                progresso(i + 1, n)
    return {"ok": True, "mb": round(total / 2**20, 1), "partes": n, "destino": resp.get("arquivo", "")}


def recebidos():
    lista = []
    for pasta, origem in ((RECEBIDOS, "recebido"), (PACOTES, "meu")):
        for f in sorted(pasta.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True) if pasta.is_dir() else []:
            try:
                with zipfile.ZipFile(f) as z:
                    man = json.loads(z.read("manifesto.json"))
            except Exception:
                continue
            lista.append({"arquivo": str(f), "nome": f.name, "origem": origem, "mb": round(f.stat().st_size / 2**20, 1),
                          "partes": man.get("partes", []), "slides": man.get("slides", []),
                          "maquina": man.get("maquina", ""), "criado": man.get("criado", "")})
    return lista


def dentro_de_pacotes(caminho):
    """Só importa arquivos das pastas de pacotes (o caminho vem da interface)."""
    p = Path(caminho).resolve()
    if p.suffix != ".zip" or p.parent not in (RECEBIDOS.resolve(), PACOTES.resolve()) or not p.is_file():
        raise ValueError("pacote inválido")
    return p


def main(argv):
    if len(argv) >= 1 and argv[0] == "exportar":
        sl = [int(x) for x in argv[argv.index("--slides") + 1].split(",")] if "--slides" in argv else None
        print(json.dumps(exportar(sl), ensure_ascii=False, indent=1))
    elif len(argv) == 2 and argv[0] == "enviar":
        print(json.dumps(enviar(argv[1], lambda i, n: print(f"  parte {i}/{n}", flush=True)), ensure_ascii=False))
    elif len(argv) == 2 and argv[0] == "importar":
        print(json.dumps(importar(argv[1]), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
