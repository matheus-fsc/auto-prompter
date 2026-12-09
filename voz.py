#!/usr/bin/env python3
"""Segue a voz: escuta o microfone, transcreve com faster-whisper e descobre em que
palavra do roteiro você está. Publica no servidor local (POST /voz) para o
teleprompter rolar até lá. Só transcreve enquanto um pedaço está sendo gravado.

Roda com o Python do venv do Whisper (o iniciar.sh cuida disso). Uso manual:
    .venv/bin/python voz.py [--fonte <source do PulseAudio/PipeWire>] [--arquivo teste.wav]
No Windows o microfone vem do sounddevice; --fonte aceita o número ou o nome do dispositivo.
Modelo e dispositivo vêm do config.py (modelo "auto": large-v3-turbo na GPU, small na CPU).
"""
import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

URL = config.URL
SR = 16000
JANELA_S = 5.0      # quanto áudio recente o Whisper ouve a cada passo
PASSO_S = 0.45      # de quanto em quanto tempo transcreve
VEL_MAX = 4.5       # palavras/s: ninguém lê mais rápido que isso; trava saltos falsos
FOLGA_PAL = 3       # palavras extras toleradas além do limite de velocidade
# volume (RMS) abaixo do qual o último meio segundo conta como pausa (config "limiar_silencio").
# Referência medida num microfone de headset: sala ~0,0003, fala 0,002 a 0,007.
LIMIAR_SILENCIO = float(config.CFG["limiar_silencio"])


def glossario():
    """Termos técnicos do roteiro (gerados pelo preparar.py). Vão como contexto para o Whisper
    escrever certo, sem lhe dar o texto que vem a seguir (isso o faria "completar" o roteiro)."""
    try:
        g = config.roteiro().get("glossario", [])
    except SystemExit:
        g = []
    return ("Glossário: " + ", ".join(g) + ".") if g else ""


GLOSSARIO = glossario()


def transcritor():
    """Whisper local ou na GPU remota (config "whisper_remoto"); ver transcricao.py."""
    import transcricao
    return transcricao.criar()


def avancar(ptr, R, W, dt_desde_ultimo):
    """Novo índice da palavra falada, dado o texto reconhecido R (normalizado).

    - só aceita um trecho reconhecido que esteja no FIM do que o Whisper ouviu (fala recente);
    - anda no máximo VEL_MAX palavras/s desde o último avanço (alucinação não dispara a rolagem);
    - nunca volta (Whisper às vezes "reouve" uma frase antiga; para refazer use Backspace).
    """
    if not R:
        return ptr
    # depois de uma pausa o limite não cresce: conta no máximo 1 s (senão uma alucinação
    # após o silêncio poderia saltar várias linhas)
    limite = ptr + FOLGA_PAL + int(VEL_MAX * min(dt_desde_ultimo, 1.0))
    R = R[-12:]
    ini = max(0, ptr - 8)
    sm = difflib.SequenceMatcher(None, R, W[ini:ptr + 140], autojunk=False)
    blocos = [b for b in sm.get_matching_blocks() if b.size >= 2 and b.a + b.size >= len(R) - 2]
    if blocos:
        b = blocos[-1]
        novo = ini + b.b + b.size - 1
        if novo > ptr and (novo - ptr <= 15 or b.size >= 3):
            return min(novo, limite)
    # palavra solta no fim ("... isso."): vale se for uma das 2 próximas do roteiro
    for k in (1, 2):
        if ptr + k < len(W) and R[-1] == W[ptr + k]:
            return min(ptr + k, limite)
    return ptr


def norm(w):
    w = unicodedata.normalize("NFD", w.lower())
    w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    w = re.sub(r"[^\w]", "", w)
    return w[:6]  # prefixo: tolera plural/conjugação ("chips"≈"chip")


def carregar_roteiro():
    """Lista global de palavras na mesma ordem/numeração que o teleprompter usa."""
    palavras, inicio_pag = [], {}
    for s in config.roteiro()["slides"]:
        inicio_pag[s["page"]] = len(palavras)
        for p in s["paras"]:
            palavras.extend(p.split())
    return palavras, inicio_pag


def http(metodo, caminho, corpo=None):
    req = urllib.request.Request(URL + caminho, method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None)
    with urllib.request.urlopen(req, timeout=2) as r:
        return json.loads(r.read() or b"{}")


class Arquivo:
    """Para testar sem microfone: toca um arquivo de áudio em tempo real no buffer."""

    def __init__(self, caminho):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", caminho, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout
        self.x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
        self.t0 = None

    def janela(self):
        if self.t0 is None:
            self.t0 = time.time()
        fim = min(len(self.x), int((time.time() - self.t0) * SR))
        j = self.x[max(0, fim - int(SR * JANELA_S)):fim]
        return np.concatenate([np.zeros(int(SR * JANELA_S) - len(j), dtype=np.float32), j])


class MicrofoneSD:
    """Microfone pelo sounddevice (PortAudio): usado no Windows e onde não há parec.
    --fonte aceita o número ou parte do nome do dispositivo (veja: python -m sounddevice)."""

    def __init__(self, fonte=None):
        import sounddevice as sd
        dev = int(fonte) if fonte and fonte.isdigit() else fonte
        self.buf = np.zeros(int(SR * JANELA_S), dtype=np.float32)
        self.trava = threading.Lock()
        try:
            self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=1600,
                                         device=dev, callback=self._chegou)
            self.stream.start()
        except sd.PortAudioError as e:
            sys.exit(f"microfone não encontrado ({e}). Confira o microfone padrão do Windows ou passe --fonte"
                     " com um dispositivo da lista: python -m sounddevice")

    def _chegou(self, dados, _frames, _tempo, _status):
        x = dados[:, 0].copy()
        with self.trava:
            self.buf = np.concatenate([self.buf[len(x):], x])

    def janela(self):
        with self.trava:
            return self.buf.copy()


class Microfone:
    """Lê o microfone padrão via parec (PulseAudio/PipeWire) num buffer circular."""

    def __init__(self, fonte=None):
        cmd = ["parec", "--format=s16le", f"--rate={SR}", "--channels=1", "--latency-msec=50"]
        if fonte:
            cmd.append(f"--device={fonte}")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        self.buf = np.zeros(int(SR * JANELA_S), dtype=np.float32)
        self.trava = threading.Lock()
        threading.Thread(target=self._ler, daemon=True).start()

    def _ler(self):
        while True:
            dados = self.proc.stdout.read(1600 * 2)  # 0,1 s
            if not dados:
                break
            x = np.frombuffer(dados, dtype=np.int16).astype(np.float32) / 32768
            with self.trava:
                self.buf = np.concatenate([self.buf[len(x):], x])

    def janela(self):
        with self.trava:
            return self.buf.copy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonte", default=None)
    ap.add_argument("--arquivo", default=None, help="teste: usa um áudio no lugar do microfone")
    args = ap.parse_args()

    palavras, inicio_pag = carregar_roteiro()
    W = [norm(w) for w in palavras]

    tr = transcritor()

    if args.arquivo:
        mic = Arquivo(args.arquivo)
    elif sys.platform == "win32" or not shutil.which("parec"):
        mic = MicrofoneSD(args.fonte)
    else:
        mic = Microfone(args.fonte)
    ptr = 0           # índice global da última palavra reconhecida
    ancora_v = -1
    ativo = False
    ultimo_envio = None
    t_avanco = time.time()

    while True:
        t_ini = time.time()
        # o teleprompter diz onde começar (slide do take) e se a escuta está ligada
        try:
            a = http("GET", "/ancora")
            if a.get("v") != ancora_v:
                ancora_v = a.get("v")
                if a.get("w") is not None:   # continua um slide a partir de uma palavra
                    ptr = max(0, int(a["w"]) - 1)
                else:
                    ptr = max(0, inicio_pag.get(int(a.get("page", 1)), 0) - 1)
                ativo = bool(a.get("ativo"))
                ultimo_envio = None
                t_avanco = time.time()
                print(f"âncora: slide {a.get('page')} (palavra {ptr + 1}) ativo={ativo}", flush=True)
        except Exception:
            time.sleep(1)
            continue

        if not ativo:
            time.sleep(0.15)
            continue

        audio = mic.janela()
        if np.sqrt(np.mean(audio[-SR // 2:] ** 2)) < LIMIAR_SILENCIO:  # pausa: não transcreve
            time.sleep(PASSO_S)
            continue

        # contexto = só o que você JÁ falou (+ glossário). Pôr o texto seguinte fazia o
        # Whisper "completar" o roteiro durante as pausas e a rolagem disparava.
        contexto = GLOSSARIO + " " + " ".join(palavras[max(0, ptr - 25):ptr + 1])
        try:
            texto = tr.stream(audio, contexto)
        except OSError as e:          # GPU remota fora do ar: tenta de novo no próximo passo
            print(f"\nfalha na transcrição: {e}", flush=True)
            time.sleep(1)
            continue
        R = [n for n in (norm(w) for w in texto.split()) if n]
        agora = time.time()
        novo = avancar(ptr, R, W, agora - t_avanco)
        if novo != ptr:
            ptr, t_avanco = novo, agora
        if ptr != ultimo_envio:
            try:
                http("POST", "/voz", {"w": ptr, "v": ancora_v})
                ultimo_envio = ptr
            except Exception:
                pass
        dt = time.time() - t_ini
        print(f"\r{dt * 1000:4.0f} ms · palavra {ptr + 1}: {palavras[ptr] if ptr < len(palavras) else ''}      ",
              end="", flush=True)
        time.sleep(max(0.0, PASSO_S - dt))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
