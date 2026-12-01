#!/usr/bin/env python3
"""Para cada vídeo dado, imprime o início da primeira palavra e o fim da última (Whisper).

Uso (com o Python do venv do Whisper): .venv/bin/python limites.py a.mp4 b.mp4 ...
Saída: uma linha JSON {"arquivo": {"ini": s, "fim": s, "dur": s, "texto": "..."}}.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voz  # noqa: E402

SR = 16000
FANTASMAS = {"musica", "legend", "amarao", "inscre", "tchau"}


def main():
    modelo, _ = voz.carregar_modelo()
    out = {}
    for arq in sys.argv[1:]:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", arq, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                             capture_output=True, check=True).stdout
        audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        segs, _ = modelo.transcribe(audio, language=voz.config.CFG["idioma"], word_timestamps=True, vad_filter=True,
                                    initial_prompt=voz.GLOSSARIO)
        ws = [w for s in segs for w in s.words if w.word.strip(" .,…")]
        # "palavras fantasma" que o Whisper inventa em ruído/silêncio no fim
        while ws and voz.norm(ws[-1].word) in FANTASMAS:
            ws.pop()
        dur = len(audio) / SR
        out[Path(arq).name] = {"ini": ws[0].start if ws else 0.0, "fim": ws[-1].end if ws else dur,
                               "dur": round(dur, 2), "texto": "".join(w.word for w in ws).strip()}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
