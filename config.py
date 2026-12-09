"""Configuração do Auto Prompter.

Valores padrão abaixo; para mudar, crie config.local.json na raiz do projeto
(não vai para o git) só com as chaves que quiser sobrescrever, por exemplo:

    {"pasta_videos": "~/Vídeos/Apresentacao", "modelo": "small"}
"""
import json
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

WINDOWS = sys.platform == "win32"

RAIZ = Path(__file__).resolve().parent
DADOS = Path(os.environ.get("AUTOPROMPTER_DADOS", RAIZ / "dados"))  # roteiro.json, slides/, teleprompter.html
RUN = RAIZ / ".run"                    # pids e logs dos processos em segundo plano

# Instalador do Windows: traz o ffmpeg em ffmpeg/bin. Pôr no PATH aqui vale para este
# processo e para todos os que ele abrir (servidor, voz, editar, cortar).
if WINDOWS and (RAIZ / "ffmpeg" / "bin" / "ffmpeg.exe").is_file():
    os.environ["PATH"] = str(RAIZ / "ffmpeg" / "bin") + os.pathsep + os.environ.get("PATH", "")

PADRAO = {
    "porta": 8765,
    "pasta_videos": "~/Videos/AutoPrompter" if WINDOWS else "~/Vídeos/AutoPrompter",
    "venv": ".venv",                   # venv com faster-whisper (criado pelo install.sh)
    "modelo": "auto",                  # auto = large-v3-turbo na GPU, small na CPU
    "dispositivo": "auto",             # auto | cuda | cpu
    "obs_perfil": "AutoPrompter",
    "obs_colecao": "AutoPrompter",
    "webcam": "" if WINDOWS else "/dev/video0",   # vazio = sem câmera (só tela)
    "navegador": "auto",               # auto ou caminho/comando do navegador
    "limiar_silencio": 0.0012,         # RMS abaixo disso = pausa (ver README)
    "idioma": "pt",                    # idioma da fala para o Whisper
}

MODELOS_HF = {
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


def carregar():
    cfg = dict(PADRAO)
    # pacote.json: padrões de um pacote pronto (instalador do Windows); o config.local.json vence
    pacote = RAIZ / "pacote.json"
    if pacote.is_file():
        cfg.update(json.loads(pacote.read_text(encoding="utf-8")))
    local = Path(os.environ.get("AUTOPROMPTER_CONFIG", RAIZ / "config.local.json"))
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
    return modelo_local(m) or MODELOS_HF.get(m, m), dev, ("float16" if dev == "cuda" else "int8")


def modelo_local(nome):
    """Pasta do modelo que veio no instalador (modelos/<nome>), para funcionar sem internet."""
    d = RAIZ / "modelos" / nome
    return str(d) if (d / "model.bin").is_file() else None


def python_venv():
    if WINDOWS and (RAIZ / "python" / "python.exe").is_file():
        return RAIZ / "python" / "python.exe"   # Python embutido do instalador, já com as libs
    v = venv_dir()
    return v / "Scripts" / "python.exe" if WINDOWS else v / "bin" / "python"


def env_utf8(env=None):
    """No Windows o console e os logs usam cp1252; força UTF-8 para os acentos não quebrarem."""
    env = dict(env if env is not None else os.environ)
    if WINDOWS:
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def comando_whisper(script, *args):
    """Comando e ambiente para rodar um script nosso com o Python do venv do Whisper.

    Põe as libs CUDA instaladas via pip (nvidia-cublas/cudnn) no LD_LIBRARY_PATH
    (no Windows, as DLLs ficam em .../bin e vão para o PATH).
    """
    v = venv_dir()
    env = env_utf8()
    libs = []
    if WINDOWS:
        pacotes = [v / "Lib" / "site-packages"]
        subs = ("nvidia/cublas/bin", "nvidia/cudnn/bin")
    else:
        pacotes = sorted((v / "lib").glob("python3*/site-packages"))
        subs = ("nvidia/cublas/lib", "nvidia/cudnn/lib")
    for sp in pacotes:
        for sub in subs:
            if (sp / sub).is_dir():
                libs.append(str(sp / sub))
    if libs:
        var = "PATH" if WINDOWS else "LD_LIBRARY_PATH"
        env[var] = os.pathsep.join(libs + [env.get(var, "")]).rstrip(os.pathsep)
    return [str(python_venv()), str(RAIZ / script), *map(str, args)], env


def obs_dir():
    """Pasta de configuração do OBS (nativo, Flatpak ou Windows)."""
    if WINDOWS:
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "obs-studio"
    for p in (Path.home() / ".config/obs-studio",
              Path.home() / ".var/app/com.obsproject.Studio/config/obs-studio"):
        if p.is_dir():
            return p
    return Path.home() / ".config/obs-studio"


def processo_vivo(pid):
    """True se o processo existe. No Windows os.kill(pid, 0) MATA o processo, por isso o ctypes."""
    if WINDOWS:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        codigo = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(codigo))
        k.CloseHandle(h)
        return bool(ok) and codigo.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def obs_rodando():
    if WINDOWS:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"], capture_output=True, text=True)
        return "obs64.exe" in r.stdout.lower()
    return subprocess.run(["pgrep", "-x", "obs"], capture_output=True).returncode == 0


def obs_exe():
    """Executável do OBS no Windows (instalação padrão ou winget)."""
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        if base:
            p = Path(base) / "obs-studio" / "bin" / "64bit" / "obs64.exe"
            if p.is_file():
                return p
    w = shutil.which("obs64")
    return Path(w) if w else None


def abrir(url):
    """Abre no programa padrão (xdg-open no Linux)."""
    if WINDOWS:
        os.startfile(url)  # noqa: S606
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    else:
        webbrowser.open(url)


def popen_solto():
    """Argumentos para um processo que continua depois que o iniciar termina."""
    if WINDOWS:
        # CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        return {"creationflags": 0x00000200 | 0x08000000}
    return {"start_new_session": True}


def roteiro():
    """Roteiro preparado: {"titulo", "glossario", "slides": [...]}."""
    f = DADOS / "roteiro.json"
    if not f.is_file():
        raise SystemExit("Roteiro não encontrado. Rode primeiro: python3 preparar.py pdf SEU_ROTEIRO.pdf (no Windows: preparar.bat texto roteiro.md)")
    return json.loads(f.read_text(encoding="utf-8"))
