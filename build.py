#!/usr/bin/env python3
"""Gera teleprompter.html a partir de template.html + dados/roteiro.json.

O iniciar.sh roda isto sozinho; rode à mão só se editar o template ou o roteiro.
"""
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

rot = config.roteiro()
slides = []
for s in rot["slides"]:
    slides.append({**s, "title": html.escape(s["title"]), "parte": s.get("parte", "Roteiro"),
                   "paras": [html.escape(p) for p in s["paras"]]})
meta = {"titulo": rot.get("titulo", "Auto Prompter"),
        "partes": list(dict.fromkeys(s["parte"] for s in slides))}
tpl = (config.RAIZ / "template.html").read_text(encoding="utf-8")
out = (tpl.replace("__DATA__", json.dumps(slides, ensure_ascii=False))
          .replace("__META__", json.dumps(meta, ensure_ascii=False))
          .replace("__TITULO__", html.escape(meta["titulo"])))
(config.DADOS / "teleprompter.html").write_text(out, encoding="utf-8")
print("ok:", config.DADOS / "teleprompter.html")
