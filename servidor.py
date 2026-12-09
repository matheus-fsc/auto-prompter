#!/usr/bin/env python3
"""Servidor local do Auto Prompter (só escuta em 127.0.0.1, porta em config.py).

Rotas:
  GET  /teleprompter.html, /slides.html, /dados/...   páginas e roteiro/slides
  GET  /estado      slide no ar (o teleprompter publica, a página de slides do OBS lê)
  GET  /obs         porta e senha do obs-websocket (para o teleprompter controlar a gravação)
  GET  /ancora      âncora do segue a voz (lida pelo voz.py)
  GET  /voz         palavra atual reconhecida (publicada pelo voz.py)
  GET  /takes       pedaços gravados, por slide
  GET  /trechos/X   vídeo de um pedaço (com suporte a Range)
  POST /estado /ancora /voz
  POST /take        guarda a gravação recém-terminada do OBS como pedaço
  POST /descartar   move um pedaço ou gravação para descartados/
  POST /cortar      corta um pedaço antes de uma palavra (Whisper acha o tempo)
  POST /exportar    roda editar.py (vídeo editado da parte)
  POST /juntar      emenda simples, sem edição
"""
import json
import re
import sys
import shutil
import subprocess
import threading
import time
import urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import pacote  # noqa: E402
from config import DADOS, DESCARTE, PORTA, RAIZ as PASTA, TRECHOS, VIDEOS  # noqa: E402

OBS_CFG = config.obs_dir() / "plugin_config/obs-websocket/config.json"
ESTATICOS = ("/teleprompter.html", "/slides.html", "/dados/")   # o resto da pasta não é servido
EXTS = {".mp4", ".mkv", ".mov"}
TAKE_RE = re.compile(r"slide-(\d+)_take(\d+)(\.\w+)$")    # slide inteiro (modo antigo)
PECA_RE = re.compile(r"slide-(\d+)_p(\d+)(\.\w+)$")       # pedaço de slide
META = TRECHOS / "pecas.json"                                # {arquivo: {w0, w1}} palavras cobertas


def ler_meta():
    try:
        return json.loads(META.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gravar_meta(m):
    TRECHOS.mkdir(parents=True, exist_ok=True)
    META.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")

estado = {"page": 1, "v": 0}
# segue-a-voz: o teleprompter fixa a âncora (slide de início, ligado/desligado);
# voz.py lê a âncora e publica a palavra atual.
# v baseado no relógio: continua único mesmo se o servidor reiniciar (voz.py compara versões)
ancora = {"page": 1, "ativo": False, "v": int(time.time() * 1000)}
voz = {"w": -1, "v": -1, "visto": 0.0}
trava = threading.Lock()


def gravacao_do_obs(caminho):
    """Só aceita arquivos que o OBS gravou na pasta da apresentação."""
    p = Path(caminho).resolve()
    if p.parent != VIDEOS.resolve() or p.suffix.lower() not in EXTS or not p.is_file():
        raise ValueError(f"arquivo inesperado: {caminho}")
    return p


def duracao(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 2)
    except ValueError:
        return 0.0


def takes():
    """Takes inteiros (modo antigo) e pedaços, estes em ordem de posição no texto (w0)."""
    inteiros, pecas = {}, {}
    meta = ler_meta()
    mudou = False
    if TRECHOS.is_dir():
        for f in TRECHOS.iterdir():
            m = TAKE_RE.match(f.name)
            if m:
                if f.name not in meta or "dur" not in meta[f.name]:
                    meta.setdefault(f.name, {})["dur"] = duracao(f)
                    mudou = True
                inteiros.setdefault(int(m.group(1)), []).append(
                    (int(m.group(2)), {"name": f.name, "dur": meta[f.name]["dur"]}))
            m = PECA_RE.match(f.name)
            if m:
                info = meta.setdefault(f.name, {})
                if "dur" not in info:
                    info["dur"] = duracao(f)
                    mudou = True
                pecas.setdefault(int(m.group(1)), []).append(
                    {"name": f.name, "w0": info.get("w0", -1), "w1": info.get("w1", -1), "dur": info["dur"]})
    if mudou:
        gravar_meta(meta)
    return {"takes": {str(k): [d for _, d in sorted(v, key=lambda x: x[0])] for k, v in sorted(inteiros.items())},
            "pecas": {str(k): sorted(v, key=lambda d: (d["w0"], d["name"])) for k, v in sorted(pecas.items())}}


def arquivos_do_slide(page, tk):
    """Pedaços em ordem, se houver; senão o último take inteiro."""
    pc = tk["pecas"].get(str(page))
    if pc:
        return [TRECHOS / d["name"] for d in pc]
    tt = tk["takes"].get(str(page))
    return [TRECHOS / tt[-1]["name"]] if tt else []


def juntar(pages, nome):
    tk = takes()
    por_slide = {p: arquivos_do_slide(p, tk) for p in pages}
    faltando = [p for p in pages if not por_slide[p]]
    usados = [f for p in pages for f in por_slide[p]]
    if not usados:
        return {"ok": False, "erro": "nenhum trecho gravado", "faltando": faltando}
    nome = re.sub(r"[^\w-]+", "_", nome).strip("_") or "final"
    destino = VIDEOS / f"final_{nome}.mp4"
    lista = TRECHOS / ".lista.txt"
    lista.write_text("".join(f"file '{u.as_posix()}'\n" for u in usados), encoding="utf-8")
    base = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lista)]
    r = subprocess.run(base + ["-c", "copy", "-movflags", "+faststart", str(destino)], capture_output=True, text=True)
    if r.returncode != 0:  # se a cópia direta falhar, re-encoda (mais lento, mas sempre funciona)
        venc = ["-c:v", "h264_nvenc", "-cq", "21"] if config.tem_gpu_nvidia() else ["-c:v", "libx264", "-crf", "20"]
        r = subprocess.run(base + [*venc, "-c:a", "aac", "-b:a", "192k",
                                   "-movflags", "+faststart", str(destino)], capture_output=True, text=True)
    lista.unlink(missing_ok=True)
    if r.returncode != 0:
        return {"ok": False, "erro": r.stderr[-400:], "faltando": faltando}
    return {"ok": True, "arquivo": str(destino), "usados": [u.name for u in usados], "faltando": faltando}


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def _video(self, nome):
        f = TRECHOS / Path(nome).name
        if not (TAKE_RE.match(f.name) or PECA_RE.match(f.name)) or not f.is_file():
            return self.send_error(404)
        size = f.stat().st_size
        ini, fim = 0, size - 1
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                ini = int(rng.group(1))
                fim = int(rng.group(2)) if rng.group(2) else size - 1
            else:
                ini = max(0, size - int(rng.group(2)))
            fim = min(fim, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {ini}-{fim}/{size}")
        else:
            self.send_response(200)
        tipo = "video/mp4" if f.suffix != ".mkv" else "video/x-matroska"
        self.send_header("Content-Type", tipo)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fim - ini + 1))
        self.end_headers()
        with open(f, "rb") as fh:
            fh.seek(ini)
            resta = fim - ini + 1
            try:
                while resta > 0:
                    bloco = fh.read(min(1 << 20, resta))
                    if not bloco:
                        break
                    self.wfile.write(bloco)
                    resta -= len(bloco)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self):
        if self.path.startswith("/pacote/lista"):
            return self._json({"pacotes": pacote.recebidos(),
                               "remoto": bool(config.CFG.get("whisper_remoto") and config.CFG.get("whisper_token"))})
        if self.path.startswith("/obs"):
            try:
                cfg = json.loads(OBS_CFG.read_text())
                return self._json({"port": cfg.get("server_port", 4455),
                                   "password": cfg.get("server_password", "") if cfg.get("auth_required") else ""})
            except Exception:
                return self._json({})
        if self.path.startswith("/estado"):
            with trava:
                return self._json(estado)
        if self.path.startswith("/ancora"):
            with trava:
                voz["visto"] = time.time()   # voz.py consulta isto várias vezes por segundo
                return self._json(ancora)
        if self.path.startswith("/voz"):
            with trava:
                return self._json({"w": voz["w"], "v": voz["v"], "vivo": time.time() - voz["visto"] < 2})
        if self.path.startswith("/takes"):
            return self._json(takes())
        if self.path.startswith("/trechos/"):
            return self._video(self.path.split("?")[0][len("/trechos/"):])
        if self.path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/teleprompter.html")
            return self.end_headers()
        caminho = self.path.split("?")[0]
        if not caminho.startswith(ESTATICOS) or ".." in caminho:
            return self.send_error(404)
        if caminho == "/teleprompter.html" or caminho.startswith("/dados/"):
            # gerados ficam em DADOS (pode estar fora da pasta do projeto)
            f = DADOS / ("teleprompter.html" if caminho == "/teleprompter.html" else caminho[len("/dados/"):])
            if not f.is_file():
                return self.send_error(404)
            self.send_response(200)
            tipo = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8",
                    ".png": "image/png"}.get(f.suffix, "application/octet-stream")
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(f.stat().st_size))
            self.end_headers()
            self.wfile.write(f.read_bytes())
            return None
        return super().do_GET()

    def do_POST(self):
        try:
            if self.path.startswith("/pacote/upload"):
                # pacote escolhido pelo navegador (veio pelo Discord, Drive...): corpo cru
                nome = Path(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                            .get("nome", ["pacote.zip"])[0]).name
                if not nome.endswith(".zip"):
                    raise ValueError("escolha o .zip do pacote")
                pacote.RECEBIDOS.mkdir(parents=True, exist_ok=True)
                destino = pacote.RECEBIDOS / nome
                restante = int(self.headers.get("Content-Length", 0))
                with open(destino, "wb") as f:
                    while restante:
                        bloco = self.rfile.read(min(restante, 1 << 20))
                        if not bloco:
                            break
                        f.write(bloco)
                        restante -= len(bloco)
                with trava:
                    return self._json(pacote.importar(destino))
            d = self._body()
            if self.path.startswith("/pacote/exportar"):
                return self._json(pacote.exportar([int(x) for x in d.get("slides", [])] or None))
            if self.path.startswith("/pacote/enviar"):
                return self._json(pacote.enviar(pacote.dentro_de_pacotes(d["arquivo"])))
            if self.path.startswith("/pacote/importar"):
                with trava:
                    return self._json(pacote.importar(pacote.dentro_de_pacotes(d["arquivo"])))
            if self.path.startswith("/estado"):
                with trava:
                    page = int(d.get("page", estado["page"]))
                    if 1 <= page <= 999:
                        estado["page"] = page
                        estado["v"] += 1
                    return self._json(estado)
            if self.path.startswith("/ancora"):
                with trava:
                    ancora["page"] = int(d.get("page", ancora["page"]))
                    ancora["ativo"] = bool(d.get("ativo"))
                    ancora["w"] = int(d["w"]) if d.get("w") is not None else None
                    ancora["v"] = max(ancora["v"] + 1, int(time.time() * 1000))
                    voz["w"], voz["v"] = -1, ancora["v"]
                    return self._json(ancora)
            if self.path.startswith("/voz"):
                with trava:
                    if int(d.get("v", -1)) == ancora["v"]:
                        voz["w"], voz["v"] = int(d["w"]), ancora["v"]
                    return self._json({"ok": True})
            if self.path.startswith("/take"):
                src = gravacao_do_obs(d["path"])
                page = int(d["page"])
                peca = "w0" in d
                with trava:
                    TRECHOS.mkdir(parents=True, exist_ok=True)
                    n = 1
                    sub = d.get("substituir")   # regravar um pedaço: novo arquivo fica no lugar do antigo
                    if sub:
                        velho = TRECHOS / Path(sub).name
                        if not PECA_RE.match(velho.name):
                            raise ValueError("pedaço inválido")
                        if velho.is_file():
                            DESCARTE.mkdir(parents=True, exist_ok=True)
                            alvo, k = DESCARTE / velho.name, 1
                            while alvo.exists():
                                alvo = DESCARTE / f"{velho.stem}~{k}{velho.suffix}"
                                k += 1
                            shutil.move(velho, alvo)
                        m = ler_meta()
                        m.pop(velho.name, None)
                        gravar_meta(m)
                        n = int(PECA_RE.match(velho.name).group(2))
                    while True:
                        nome = f"slide-{page:02d}_p{n:02d}" if peca else f"slide-{page:02d}_take{n}"
                        dst = TRECHOS / f"{nome}{src.suffix.lower()}"
                        if not any(TRECHOS.glob(f"{nome}.*")):
                            break
                        n += 1
                    shutil.move(src, dst)
                    if peca:
                        m = ler_meta()
                        m[dst.name] = {"w0": int(d["w0"]), "w1": int(d["w1"]), "dur": duracao(dst)}
                        gravar_meta(m)
                return self._json({"ok": True, "name": dst.name, "take": n})
            if self.path.startswith("/descartar"):
                if "path" in d:
                    src = gravacao_do_obs(d["path"])
                else:
                    src = TRECHOS / Path(d["name"]).name
                    if not (TAKE_RE.match(src.name) or PECA_RE.match(src.name)) or not src.is_file():
                        raise ValueError("take não encontrado")
                    with trava:
                        m = ler_meta()
                        if m.pop(src.name, None) is not None:
                            gravar_meta(m)
                DESCARTE.mkdir(parents=True, exist_ok=True)
                alvo = DESCARTE / src.name
                k = 1
                while alvo.exists():   # não sobrescreve descartes anteriores
                    alvo = DESCARTE / f"{src.stem}~{k}{src.suffix}"
                    k += 1
                shutil.move(src, alvo)
                return self._json({"ok": True})
            if self.path.startswith("/cortar"):
                # corta um pedaço antes da palavra d["w"] (para regravar dali em diante)
                f = TRECHOS / Path(d["name"]).name
                if not PECA_RE.match(f.name) or not f.is_file():
                    raise ValueError("pedaço não encontrado")
                info = ler_meta().get(f.name, {})
                cmd, env = config.comando_whisper("cortar.py", f, info.get("w0", -1), int(d["w"]))
                r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
                linhas = [x for x in r.stdout.splitlines() if x.startswith("{")]
                res = json.loads(linhas[-1]) if linhas else {"ok": False, "erro": r.stderr[-300:]}
                if not res.get("ok"):
                    return self._json(res)
                with trava:
                    DESCARTE.mkdir(parents=True, exist_ok=True)
                    alvo, k = DESCARTE / f.name, 1
                    while alvo.exists():
                        alvo = DESCARTE / f"{f.stem}~{k}{f.suffix}"
                        k += 1
                    shutil.move(f, alvo)                 # original inteiro fica guardado
                    shutil.move(res["saida"], f)
                    m = ler_meta()
                    m[f.name] = {**info, "w1": res["w1"], "dur": duracao(f)}
                    gravar_meta(m)
                return self._json({"ok": True, "t": res["t"], "w1": res["w1"]})
            if self.path.startswith("/exportar"):
                parte = str(d.get("parte", ""))
                args = [] if parte in ("", "Tudo") else ["--parte", parte]
                r = subprocess.run([sys.executable, "-I", str(PASTA / "editar.py"), *args],
                                   capture_output=True, text=True, timeout=900)
                if r.returncode != 0:
                    return self._json({"ok": False, "erro": (r.stderr or r.stdout)[-400:]})
                arq = re.search(r"salvo em (.+)", r.stdout)
                dur = re.search(r"→ ([\d.]+)s", r.stdout)
                return self._json({"ok": True, "arquivo": arq.group(1).strip() if arq else "",
                                   "duracao": float(dur.group(1)) if dur else 0, "log": r.stdout[-1500:]})
            if self.path.startswith("/juntar"):
                return self._json(juntar([int(p) for p in d.get("pages", [])], d.get("nome", "final")))
        except Exception as e:
            return self._json({"ok": False, "erro": str(e)}, 400)
        self.send_error(404)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), partial(Handler, directory=str(PASTA)))
    print(f"Auto Prompter em http://127.0.0.1:{PORTA}/teleprompter.html", flush=True)
    srv.serve_forever()
