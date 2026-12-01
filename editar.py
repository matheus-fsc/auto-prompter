#!/usr/bin/env python3
"""Edição final, discreta (o vídeo vai entrar num vídeo maior).

1. Ordena os pedaços gravados (slide, depois posição no texto).
2. Em cada pedaço corta o silêncio do começo/fim (sobra da contagem e da folga),
   deixando uma respiração curta.
3. Emenda tudo com micro-fades de áudio (sem estalo nas junções).
4. Áudio: passa-alta 80 Hz, redução leve de ruído e normalização em 2 passadas (-16 LUFS).
5. Saída: 1920x1080, 30 fps, H.264 + AAC 48 kHz, cortes secos (sem título/música/transição).

Uso: editar.py [--parte NOME] [--saida arquivo.mp4]   (sem --parte: todas as partes gravadas)
Os pedaços originais não são alterados.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from config import TRECHOS, VIDEOS  # noqa: E402

PECA_RE = re.compile(r"slide-(\d+)_p(\d+)\.mp4$")

LIMIAR_DB = -58      # abaixo disso é silêncio (sala ~-70 dB, sua voz -55 a -43 dB)
RESPIRO_INI = 0.25   # s mantidos antes da primeira fala do pedaço
RESPIRO_FIM = 0.40   # s mantidos depois da última fala


def rodar(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def duracao(f):
    return float(rodar(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]).stdout)


def fala(f):
    """(início, fim) da fala no pedaço, pelo detector de silêncio do ffmpeg."""
    dur = duracao(f)
    log = rodar(["ffmpeg", "-hide_banner", "-i", str(f), "-af", f"silencedetect=n={LIMIAR_DB}dB:d=0.2",
                 "-vn", "-f", "null", "-"]).stderr
    ini = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    fim = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    a, b = 0.0, dur
    if ini and ini[0] < 0.05 and fim:          # silêncio já no começo
        a = fim[0]
    if ini and (len(fim) < len(ini)):           # silêncio que vai até o fim
        b = ini[-1]
    elif ini and fim and abs(fim[-1] - dur) < 0.1:
        b = ini[-1]
    if b <= a:                                   # nada detectado: mantém tudo
        a, b = 0.0, dur
    return max(0.0, a - RESPIRO_INI), min(dur, b + RESPIRO_FIM), dur


def limites_whisper(arquivos):
    """Início/fim da fala de cada pedaço pelo Whisper (tempo por palavra)."""
    cmd, env = config.comando_whisper("limites.py", *arquivos)
    if not Path(cmd[0]).exists():
        return {}
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    linhas = [x for x in r.stdout.splitlines() if x.startswith("{")]
    return json.loads(linhas[-1]) if linhas else {}


def video_enc():
    """H.264: NVENC se houver GPU NVIDIA, senão libx264."""
    if config.tem_gpu_nvidia():
        return ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-profile:v", "high"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high"]


def pedacos(paginas):
    meta = json.loads((TRECHOS / "pecas.json").read_text(encoding="utf-8"))
    lista = []
    for f in TRECHOS.glob("slide-*_p*.mp4"):
        m = PECA_RE.match(f.name)
        if m and int(m.group(1)) in paginas:
            lista.append((int(m.group(1)), meta.get(f.name, {}).get("w0", 0), f))
    return [f for _, _, f in sorted(lista)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parte", default=None, help="nome da parte (como no roteiro); padrão: todas")
    ap.add_argument("--saida", default=None)
    args = ap.parse_args()

    slides = config.roteiro()["slides"]
    partes = list(dict.fromkeys(s["parte"] for s in slides))
    if args.parte and args.parte not in partes:
        raise SystemExit(f"parte desconhecida: {args.parte}. Partes do roteiro: {', '.join(partes)}")
    paginas = {s["page"] for s in slides if args.parte in (None, s["parte"])}
    arquivos = pedacos(paginas)
    if not arquivos:
        raise SystemExit("nenhum pedaço gravado")

    nome = re.sub(r"[^\w-]+", "_", args.parte or "completo").strip("_")
    saida = Path(args.saida) if args.saida else VIDEOS / f"{nome}_editado.mp4"
    tmp = VIDEOS / ".edicao_tmp.mkv"

    # 1-3: corta silêncios e emenda (vídeo final já aqui; áudio em PCM para medir)
    entradas, filtros, rotulos = [], [], []
    total_antes = total_depois = 0.0
    print("pedaço                 original   cortado    mantém")
    lim = limites_whisper(arquivos)
    for i, f in enumerate(arquivos):
        if f.name in lim:
            L = lim[f.name]
            dur = duracao(f)
            a, b = max(0.0, L["ini"] - RESPIRO_INI), min(dur, L["fim"] + RESPIRO_FIM)
        else:                      # sem Whisper: detector de silêncio do ffmpeg
            a, b, dur = fala(f)
        total_antes += dur
        total_depois += b - a
        print(f"{f.name:22} {dur:7.2f}s  {a:5.2f} a {b:5.2f}s  {b - a:6.2f}s")
        entradas += ["-i", str(f)]
        filtros.append(f"[{i}:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,fps=30,format=yuv420p[v{i}]")
        filtros.append(f"[{i}:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                       f"afade=t=in:d=0.02,afade=t=out:st={max(0, b - a - 0.03):.3f}:d=0.03[a{i}]")
        rotulos.append(f"[v{i}][a{i}]")
    filtros.append("".join(rotulos) + f"concat=n={len(arquivos)}:v=1:a=1[v][acat]")
    filtros.append("[acat]highpass=f=80,afftdn=nr=10:nf=-60[a]")
    r = rodar(["ffmpeg", "-v", "error", "-y", *entradas, "-filter_complex", ";".join(filtros),
               "-map", "[v]", "-map", "[a]", *video_enc(), "-c:a", "pcm_s16le", str(tmp)])
    if r.returncode:
        raise SystemExit(r.stderr[-800:])

    # 4: normalização em duas passadas
    medida = rodar(["ffmpeg", "-hide_banner", "-i", str(tmp), "-af",
                    "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-vn", "-f", "null", "-"]).stderr
    m = json.loads(medida[medida.rindex("{"):medida.rindex("}") + 1])
    ln = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    r = rodar(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-c:v", "copy", "-af", ln + ",aresample=48000",
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(saida)])
    tmp.unlink(missing_ok=True)
    if r.returncode:
        raise SystemExit(r.stderr[-800:])
    print(f"\nvolume antes: {float(m['input_i']):.1f} LUFS → -16 LUFS")
    print(f"duração: {total_antes:.1f}s → {total_depois:.1f}s (cortou {total_antes - total_depois:.1f}s de silêncio)")
    print(f"salvo em {saida}")


if __name__ == "__main__":
    main()
