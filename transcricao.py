"""Transcrição com Whisper, local ou numa GPU remota (servidor_gpu.py).

    tr = transcricao.criar()          # Local() ou Remoto(), conforme o config
    tr.stream(audio, prompt)          # texto rápido (segue a voz)
    tr.palavras(audio, prompt, vad)   # [(palavra, início, fim)] para cortar/limites

audio: numpy float32 mono 16 kHz. Com "whisper_remoto" no config.local.json, o áudio vai
para o servidor_gpu.py de outra máquina (por exemplo pela Tailscale) e esta máquina nem
precisa de GPU nem do modelo.
"""
import base64
import json
import time
import urllib.request

import numpy as np

import config

SR = 16000


class Local:
    def __init__(self):
        from faster_whisper import WhisperModel
        nome, dev, tipo = config.modelo()
        t0 = time.time()
        try:
            self.m = WhisperModel(nome, device=dev, compute_type=tipo)
        except Exception as e:  # CUDA indisponível: cai para a CPU com um modelo menor
            if dev != "cuda":
                raise
            print(f"GPU indisponível ({e}); usando CPU com o modelo small", flush=True)
            nome, dev = config.modelo_local("small") or "small", "cpu"
            self.m = WhisperModel(nome, device="cpu", compute_type="int8")
        self.descricao = f"{nome} ({dev}, local)"
        self.dispositivo = dev
        print(f"modelo {self.descricao} carregado em {time.time() - t0:.1f}s", flush=True)

    def stream(self, audio, prompt, idioma=None):
        segs, _ = self.m.transcribe(audio, language=idioma or config.CFG["idioma"], beam_size=1, best_of=1,
                                    temperature=0.0, condition_on_previous_text=False, initial_prompt=prompt,
                                    vad_filter=False, without_timestamps=True)
        return " ".join(s.text for s in segs)

    def palavras(self, audio, prompt, vad=False, idioma=None):
        segs, _ = self.m.transcribe(audio, language=idioma or config.CFG["idioma"], word_timestamps=True,
                                    vad_filter=vad, initial_prompt=prompt)
        return [(w.word, w.start, w.end) for s in segs for w in s.words]


class Remoto:
    """Cliente do servidor_gpu.py. O áudio vai como PCM 16 bits (5 s ~ 160 KB)."""

    def __init__(self, url, token):
        self.url, self.token = url.rstrip("/"), token
        info = self._get("/info")
        self.descricao = f"{info.get('modelo')} ({info.get('dispositivo')}, remoto em {self.url})"
        self.dispositivo = "remoto"
        print(f"usando GPU remota: {self.descricao}", flush=True)

    def _get(self, caminho):
        req = urllib.request.Request(self.url + caminho, headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def _post(self, modo, audio, prompt, vad, idioma, timeout):
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        req = urllib.request.Request(
            f"{self.url}/transcrever?modo={modo}&vad={int(vad)}&idioma={idioma or config.CFG['idioma']}",
            data=pcm, method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/octet-stream",
                     "X-Prompt": base64.b64encode((prompt or "").encode()).decode()})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def stream(self, audio, prompt, idioma=None):
        return self._post("stream", audio, prompt, False, idioma, 10)["texto"]

    def palavras(self, audio, prompt, vad=False, idioma=None):
        return [tuple(x) for x in self._post("palavras", audio, prompt, vad, idioma, 300)["palavras"]]


def criar():
    url = config.CFG.get("whisper_remoto")
    if url and config.CFG.get("whisper_token"):
        try:
            return Remoto(url, config.CFG["whisper_token"])
        except OSError as e:   # Tailscale desligada ou GPU emprestada fora do ar: segue na CPU
            print(f"GPU remota {url} indisponível ({e}); usando o Whisper local", flush=True)
    return Local()
