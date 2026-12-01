#!/usr/bin/env python3
"""Sobe tudo o que o Auto Prompter precisa e abre o teleprompter.

    python3 iniciar.py              servidor + segue a voz + OBS + teleprompter em tela cheia
    python3 iniciar.py --janela     teleprompter em janela (não em tela cheia)
    python3 iniciar.py --sem-obs    não abre o OBS
    python3 iniciar.py --so-servicos só servidor e segue a voz (sem OBS e sem navegador)
    python3 iniciar.py --parar      encerra o servidor e o segue a voz
    python3 iniciar.py --status     mostra o que está rodando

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
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def iniciar_bg(nome, cmd, env=None):
    RUN.mkdir(exist_ok=True)
    log = open(RUN / f"{nome}.log", "ab")
    p = subprocess.Popen(cmd, cwd=RAIZ, env=env, stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    (RUN / f"{nome}.pid").write_text(str(p.pid))
    return p.pid


def servidor_ok():
    try:
        urllib.request.urlopen(URL + "/estado", timeout=1).read()
        return True
    except OSError:
        return False


def obs_rodando():
    return subprocess.run(["pgrep", "-x", "obs"], capture_output=True).returncode == 0


def abrir_obs():
    args = ["--profile", CFG["obs_perfil"], "--collection", CFG["obs_colecao"], "--disable-shutdown-check"]
    if shutil.which("obs"):
        cmd = ["obs", *args]
    elif shutil.which("flatpak") and subprocess.run(["flatpak", "info", "com.obsproject.Studio"],
                                                    capture_output=True).returncode == 0:
        cmd = ["flatpak", "run", "com.obsproject.Studio", *args]
    else:
        print("  OBS não encontrado: instale o OBS Studio (veja o README)")
        return
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    print("  OBS aberto")


def abrir_navegador(janela):
    url = URL + "/teleprompter.html"
    nav = CFG["navegador"]
    exe = shutil.which(nav) if nav != "auto" else next((shutil.which(n) for n in NAVEGADORES if shutil.which(n)), None)
    if exe:
        cmd = [exe, f"--app={url}", f"--user-data-dir={RUN / 'navegador'}"]
        if not janela:
            cmd.insert(1, "--start-fullscreen")
    else:
        print("  Chrome/Chromium não encontrado: abrindo no navegador padrão (sem modo tela cheia)")
        cmd = ["xdg-open", url]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    print(f"  teleprompter: {url}")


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
    a = ap.parse_args()
    if a.parar:
        return parar()
    if a.status:
        return status()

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
            print("  AVISO: venv do Whisper não encontrado; rode ./install.sh. Sem ele, use a tecla T"
                  " para rolar por tempo em vez de seguir a voz.")

    if a.so_servicos:
        return
    if not a.sem_obs and not obs_rodando():
        abrir_obs()
    abrir_navegador(a.janela)


if __name__ == "__main__":
    main()
