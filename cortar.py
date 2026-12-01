#!/usr/bin/env python3
"""Corta um pedaço gravado logo antes de uma palavra do roteiro.

Uso: cortar.py <arquivo.mp4> <w0 do pedaço> <palavra de corte>
Transcreve o pedaço com tempos por palavra (faster-whisper), alinha com o roteiro,
acha quando a palavra de corte começa e grava só o que vem antes dela.
Imprime um JSON: {"ok": true, "t": segundos, "w1": última palavra mantida} ou {"ok": false, "erro": ...}.
O arquivo original NÃO é alterado: a saída vai para <arquivo>.cortado.mp4 (o servidor troca).
"""
import difflib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voz  # noqa: E402  (reaproveita roteiro, normalização e glossário)

SR = 16000


def main():
    arq, w0, wc = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    palavras, _ = voz.carregar_roteiro()
    W = [voz.norm(w) for w in palavras]

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", arq, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    dur = len(audio) / SR

    modelo, _ = voz.carregar_modelo()
    segs, _ = modelo.transcribe(audio, language=voz.config.CFG["idioma"], word_timestamps=True, initial_prompt=voz.GLOSSARIO)
    ouv = [(voz.norm(w.word), w.start, w.end) for s in segs for w in s.words]
    ouv = [x for x in ouv if x[0]]
    if not ouv:
        return {"ok": False, "erro": "não reconheci fala no pedaço"}

    # alinha o que foi ouvido com o roteiro a partir do começo do pedaço
    ref = W[w0:wc + 40]
    sm = difflib.SequenceMatcher(None, [x[0] for x in ouv], ref, autojunk=False)
    mapa = {}  # índice no roteiro -> (início, fim) no áudio
    for b in sm.get_matching_blocks():
        for k in range(b.size):
            mapa[w0 + b.b + k] = ouv[b.a + k][1:]

    if wc in mapa:
        ini_wc = mapa[wc][0]
        antes = [i for i in mapa if i < wc]
        fim_ant = mapa[max(antes)][1] if antes else 0.0
        t = (fim_ant + ini_wc) / 2 if ini_wc - fim_ant < 0.6 else ini_wc - 0.15
    else:
        # palavra de corte não reconhecida: corta depois da última palavra anterior reconhecida
        antes = [i for i in mapa if i < wc]
        if not antes:
            return {"ok": False, "erro": "não achei onde cortar (nenhuma palavra antes do corte reconhecida)"}
        t = mapa[max(antes)][1] + 0.15
    t = max(0.3, min(t, dur))

    saida = arq + ".cortado.mp4"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", arq, "-t", f"{t:.3f}",
                        *(["-c:v", "h264_nvenc", "-cq", "19"] if voz.config.tem_gpu_nvidia()
                          else ["-c:v", "libx264", "-crf", "18", "-preset", "fast"]),
                        "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", saida], capture_output=True, text=True)
    if r.returncode != 0:
        return {"ok": False, "erro": r.stderr[-300:]}
    return {"ok": True, "t": round(t, 2), "w1": wc - 1, "saida": saida}


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "erro": str(e)}, ensure_ascii=False))
