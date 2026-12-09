#!/usr/bin/env python3
"""Sobe tudo o que o Auto Prompter precisa e abre o teleprompter.

    python3 iniciar.py              servidor + segue a voz + OBS + teleprompter em tela cheia
    python3 iniciar.py --janela     teleprompter em janela (não em tela cheia)
    python3 iniciar.py --sem-obs    não abre o OBS
    python3 iniciar.py --so-servicos só servidor e segue a voz (sem OBS e sem navegador)
    python3 iniciar.py --parar      encerra o servidor e o segue a voz
    python3 iniciar.py --status     mostra o que está rodando
    python3 iniciar.py --gpu        empresta a sua GPU (servidor_gpu.py) e abre a página de controle
    python3 iniciar.py --gpu --publico   idem, e abre um túnel https (cloudflared): quem usa não precisa de VPN
    python3 iniciar.py --parar-gpu  encerra o servidor de GPU

Cada parte só é iniciada se ainda não estiver rodando; pode rodar de novo sem duplicar nada.
Logs em .run/servidor.log e .run/voz.log.
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from config import CFG, RAIZ, RUN, URL  # noqa: E402

NAVEGADORES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser",
               "brave-browser", "brave", "microsoft-edge-stable")


def vivo(nome):
    f = RUN / f"{nome}.pid"
    try:
        pid = int(f.read_text())
    except (OSError, ValueError):
        return None
    return pid if config.processo_vivo(pid) else None


def iniciar_bg(nome, cmd, env=None):
    RUN.mkdir(exist_ok=True)
    log = open(RUN / f"{nome}.log", "ab")
    p = subprocess.Popen(cmd, cwd=RAIZ, env=config.env_utf8(env), stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, **config.popen_solto())
    (RUN / f"{nome}.pid").write_text(str(p.pid))
    return p.pid


def servidor_ok():
    try:
        urllib.request.urlopen(URL + "/estado", timeout=1).read()
        return True
    except OSError:
        return False


def obs_rodando():
    return config.obs_rodando()


def abrir_obs():
    args = ["--profile", CFG["obs_perfil"], "--collection", CFG["obs_colecao"], "--disable-shutdown-check"]
    cwd = None
    if config.WINDOWS:
        exe = config.obs_exe()
        if not exe:
            print("  OBS não encontrado: instale o OBS Studio (rode o instalar.bat)")
            return
        cmd, cwd = [str(exe), *args], exe.parent   # o OBS no Windows precisa rodar da pasta dele
    elif shutil.which("obs"):
        cmd = ["obs", *args]
    elif shutil.which("flatpak") and subprocess.run(["flatpak", "info", "com.obsproject.Studio"],
                                                    capture_output=True).returncode == 0:
        cmd = ["flatpak", "run", "com.obsproject.Studio", *args]
    else:
        print("  OBS não encontrado: instale o OBS Studio (veja o README)")
        return
    subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **config.popen_solto())
    print("  OBS aberto")


def navegador_windows():
    """Chrome ou Edge nos caminhos padrão do Windows (o Edge vem com o sistema)."""
    bases = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for rel in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe",
                "BraveSoftware/Brave-Browser/Application/brave.exe"):
        for b in bases:
            if b and (Path(b) / rel).is_file():
                return str(Path(b) / rel)
    return None


def abrir_navegador(janela):
    url = URL + "/teleprompter.html"
    if CFG.get("parte_inicial"):   # pacote pronto: abre na parte de quem vai gravar
        url += "?parte=" + urllib.parse.quote(CFG["parte_inicial"])
    nav = CFG["navegador"]
    if nav != "auto":
        exe = shutil.which(nav) or (nav if Path(nav).is_file() else None)
    elif config.WINDOWS:
        exe = navegador_windows()
    else:
        exe = next((shutil.which(n) for n in NAVEGADORES if shutil.which(n)), None)
    if exe:
        cmd = [exe, f"--app={url}", f"--user-data-dir={RUN / 'navegador'}"]
        if not janela:
            cmd.insert(1, "--start-fullscreen")
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **config.popen_solto())
    else:
        print("  Chrome/Chromium não encontrado: abrindo no navegador padrão (sem modo tela cheia)")
        config.abrir(url)
    print(f"  teleprompter: {url}")


def gpu():
    porta = int(CFG.get("gpu_porta", 8770))
    if not vivo("gpu"):
        cmd, env = config.comando_whisper("servidor_gpu.py")
        if not Path(cmd[0]).exists():
            sys.exit("venv do Whisper não encontrado: rode ./install.sh (no Windows, instalar.bat)")
        iniciar_bg("gpu", cmd, env)
        print("  servidor de GPU iniciado (o modelo leva alguns segundos para carregar)")
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{porta}/status", timeout=1).read()
                break
            except OSError:
                time.sleep(0.2)
    url = f"http://127.0.0.1:{porta}/"
    print(f"  página de controle: {url}")
    config.abrir(url)


def cloudflared():
    return shutil.which("cloudflared") or next(
        (str(p) for p in (Path.home() / ".local/bin/cloudflared",) if p.is_file()), None)


def tunel(porta):
    """Túnel rápido da Cloudflare (trycloudflare.com) para o servidor de GPU. Funciona atrás
    de CGNAT, sem abrir porta no roteador, e já entrega https. O endereço muda a cada vez
    que o túnel sobe; ele fica em .run/gpu_url_publica e aparece na página de controle."""
    exe = cloudflared()
    if not exe:
        sys.exit("cloudflared não encontrado: instale (pacote cloudflared) ou rode sem --publico")
    arq = RUN / "gpu_url_publica"
    if not vivo("tunel"):
        arq.unlink(missing_ok=True)
        (RUN / "tunel.log").unlink(missing_ok=True)
        iniciar_bg("tunel", [exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{porta}"])
        print("  túnel público iniciando...")
    import re
    for _ in range(150):
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", (RUN / "tunel.log").read_text(errors="replace")
                      if (RUN / "tunel.log").exists() else "")
        if m:
            arq.write_text(m.group(0))
            break
        time.sleep(0.2)
    if not arq.exists():
        print("  ERRO: o túnel não informou o endereço (veja .run/tunel.log)")
        return
    print(f"\n  Mande isto para a outra pessoa (o token é segredo, mande por mensagem privada):\n"
          f"    endereço: {arq.read_text()}\n    token:    {(RUN / 'gpu_token').read_text().strip()}\n")


def parar():
    for nome in ("voz", "servidor"):
        pid = vivo(nome)
        if pid:
            os.kill(pid, signal.SIGTERM)
            print(f"  {nome} encerrado (pid {pid})")
        (RUN / f"{nome}.pid").unlink(missing_ok=True)


def status():
    print(f"  servidor:  {'rodando' if servidor_ok() else 'parado'} ({URL})")
    print(f"  voz:       {'rodando' if vivo('voz') else 'parado'}")
    print(f"  GPU compartilhada: {'ligada' if vivo('gpu') else 'desligada'}")
    if CFG.get("whisper_remoto"):
        print(f"  usando GPU remota: {CFG['whisper_remoto']}")
    print(f"  OBS:       {'aberto' if obs_rodando() else 'fechado'}")
    nome, dev, _ = config.modelo()
    print(f"  Whisper:   {nome} em {dev} (venv: {config.venv_dir()})")
    print(f"  vídeos:    {config.VIDEOS}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--janela", action="store_true")
    ap.add_argument("--sem-obs", action="store_true")
    ap.add_argument("--so-servicos", action="store_true")
    ap.add_argument("--parar", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--gpu", action="store_true")
    ap.add_argument("--parar-gpu", action="store_true")
    ap.add_argument("--publico", action="store_true", help="com --gpu: túnel https público (cloudflared)")
    a = ap.parse_args()
    if a.parar:
        return parar()
    if a.status:
        return status()
    if a.parar_gpu:
        for nome, txt in (("tunel", "túnel público"), ("gpu", "servidor de GPU")):
            pid = vivo(nome)
            if pid:
                os.kill(pid, signal.SIGTERM)
                print(f"  {txt} encerrado (pid {pid})")
            (RUN / f"{nome}.pid").unlink(missing_ok=True)
        (RUN / "gpu_url_publica").unlink(missing_ok=True)
        return None
    if a.gpu:
        gpu()
        if a.publico:
            tunel(int(CFG.get("gpu_porta", 8770)))
        return None

    config.roteiro()  # sai com instrução clara se o roteiro ainda não foi preparado
    subprocess.run([sys.executable, "-I", str(RAIZ / "build.py")], check=True, stdout=subprocess.DEVNULL)

    if not servidor_ok():
        iniciar_bg("servidor", [sys.executable, "-I", str(RAIZ / "servidor.py")])
        for _ in range(50):
            if servidor_ok():
                break
            time.sleep(0.1)
        print("  servidor iniciado" if servidor_ok() else "  ERRO: servidor não subiu (veja .run/servidor.log)")

    if not vivo("voz"):
        cmd, env = config.comando_whisper("voz.py")
        if Path(cmd[0]).exists():
            iniciar_bg("voz", cmd, env)
            print("  segue a voz iniciado (o modelo leva alguns segundos para carregar)")
        else:
            print("  AVISO: venv do Whisper não encontrado; rode ./install.sh (Windows: instalar.bat). Sem ele, use a tecla T"
                  " para rolar por tempo em vez de seguir a voz.")

    if a.so_servicos:
        return
    if not a.sem_obs and not obs_rodando():
        abrir_obs()
    abrir_navegador(a.janela)


def avisar(msg):
    """Sem terminal (pythonw, atalho do Windows) o print some: mostra uma caixa de mensagem."""
    if config.WINDOWS and sys.stdout is None:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(msg), "Auto Prompter", 0x10)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            avisar(e.code)
        raise
    except Exception as e:
        avisar(f"Erro ao abrir o Auto Prompter: {e}")
        raise
