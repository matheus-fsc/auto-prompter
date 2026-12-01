"""Configuração do Auto Prompter.

Valores padrão abaixo; para mudar, crie config.local.json na raiz do projeto
(não vai para o git) só com as chaves que quiser sobrescrever, por exemplo:

    {"pasta_videos": "~/Vídeos/Apresentacao", "modelo": "small"}
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DADOS = Path(os.environ.get("AUTOPROMPTER_DADOS", RAIZ / "dados"))  # roteiro.json, slides/, teleprompter.html
RUN = RAIZ / ".run"                    # pids e logs dos processos em segundo plano

PADRAO = {
    "porta": 8765,
    "pasta_videos": "~/Vídeos/AutoPrompter",
    "venv": ".venv",                   # venv com faster-whisper (criado pelo install.sh)
    "modelo": "auto",                  # auto = large-v3-turbo na GPU, small na CPU
    "dispositivo": "auto",             # auto | cuda | cpu
    "obs_perfil": "AutoPrompter",
    "obs_colecao": "AutoPrompter",
    "webcam": "/dev/video0",
    "navegador": "auto",               # auto ou caminho/comando do navegador
    "limiar_silencio": 0.0012,         # RMS abaixo disso = pausa (ver README)
    "idioma": "pt",                    # idioma da fala para o Whisper
}

MODELOS_HF = {
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


def carregar():
    cfg = dict(PADRAO)
    local = RAIZ / "config.local.json"
    if local.is_file():
        cfg.update(json.loads(local.read_text(encoding="utf-8")))
    return cfg


CFG = carregar()
PORTA = int(os.environ.get("AUTOPROMPTER_PORTA", CFG["porta"]))
URL = f"http://127.0.0.1:{PORTA}"
VIDEOS = Path(os.path.expanduser(os.environ.get("AUTOPROMPTER_VIDEOS", CFG["pasta_videos"])))
TRECHOS = VIDEOS / "trechos"
DESCARTE = VIDEOS / "descartados"


def venv_dir():
    v = Path(os.path.expanduser(CFG["venv"]))
    return v if v.is_absolute() else RAIZ / v


def tem_gpu_nvidia():
    return shutil.which("nvidia-smi") is not None and subprocess.run(
        ["nvidia-smi", "-L"], capture_output=True).returncode == 0


def dispositivo():
    d = CFG["dispositivo"]
    return ("cuda" if tem_gpu_nvidia() else "cpu") if d == "auto" else d


def modelo():
    """(nome no Hugging Face, device, compute_type) para o faster-whisper."""
    dev = dispositivo()
    m = CFG["modelo"]
    if m == "auto":
        m = "large-v3-turbo" if dev == "cuda" else "small"
    return MODELOS_HF.get(m, m), dev, ("float16" if dev == "cuda" else "int8")


def comando_whisper(script, *args):
    """Comando e ambiente para rodar um script nosso com o Python do venv do Whisper.

    Põe as libs CUDA instaladas via pip (nvidia-cublas/cudnn) no LD_LIBRARY_PATH.
    """
    v = venv_dir()
    py = v / "bin" / "python"
    env = dict(os.environ)
    libs = []
    for sp in sorted((v / "lib").glob("python3*/site-packages")):
        for sub in ("nvidia/cublas/lib", "nvidia/cudnn/lib"):
            if (sp / sub).is_dir():
                libs.append(str(sp / sub))
    if libs:
        env["LD_LIBRARY_PATH"] = ":".join(libs + [env.get("LD_LIBRARY_PATH", "")]).rstrip(":")
    return [str(py), str(RAIZ / script), *map(str, args)], env


def obs_dir():
    """Pasta de configuração do OBS (nativo ou Flatpak)."""
    for p in (Path.home() / ".config/obs-studio",
              Path.home() / ".var/app/com.obsproject.Studio/config/obs-studio"):
        if p.is_dir():
            return p
    return Path.home() / ".config/obs-studio"


def roteiro():
    """Roteiro preparado: {"titulo", "glossario", "slides": [...]}."""
    f = DADOS / "roteiro.json"
    if not f.is_file():
        raise SystemExit("Roteiro não encontrado. Rode primeiro: python3 preparar.py pdf SEU_ROTEIRO.pdf")
    return json.loads(f.read_text(encoding="utf-8"))
