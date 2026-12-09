#!/usr/bin/env python3
"""Cria no OBS o perfil e a coleção de cenas do Auto Prompter e liga o obs-websocket.

    python3 configurar_obs.py

- Perfil (config "obs_perfil"): 1920x1080 a 30 fps, gravação em MP4 híbrido na pasta de vídeos,
  encoder NVENC se houver GPU NVIDIA, senão x264.
- Coleção (config "obs_colecao") com duas cenas:
    "Slides + câmera": slide (fonte Navegador ligada ao teleprompter) e webcam no canto
    "Só câmera":       só a webcam
  Sem webcam (config "webcam" vazio, padrão no Windows): cenas "Slides", "Tela" e "Janela".
- obs-websocket: liga o servidor na porta 4455 com senha (mantém a senha se já existir).

O OBS precisa estar fechado. A configuração atual do OBS é copiada antes para um backup.
Perfis e coleções que já existam com o mesmo nome são substituídos.
"""
import json
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from config import CFG, URL, VIDEOS  # noqa: E402

LARGURA, ALTURA = 1920, 1080


def slug(nome):
    return re.sub(r"[^\w-]", "", nome.replace(" ", "_")) or "AutoPrompter"


def modo_webcam(dev):
    """Melhor modo 16:9 da webcam (prefere MJPG); None se não der para descobrir."""
    if not shutil.which("v4l2-ctl"):
        return None
    txt = subprocess.run(["v4l2-ctl", "-d", dev, "--list-formats-ext"], capture_output=True, text=True).stdout
    melhor, fmt = None, None
    for bloco in re.split(r"\[\d+\]: ", txt)[1:]:
        f = re.match(r"'(\w+)'", bloco)
        if not f:
            continue
        for w, h in re.findall(r"Size: Discrete (\d+)x(\d+)", bloco):
            w, h = int(w), int(h)
            if w <= 1920 and abs(w / h - 16 / 9) < 0.02:
                chave = (w * h, f.group(1) == "MJPG")
                if melhor is None or chave > melhor[0]:
                    melhor, fmt = (chave, w, h), f.group(1)
    if not melhor:
        return None
    fourcc = int.from_bytes(fmt.encode(), "little")
    return {"pixelformat": fourcc, "resolution": (melhor[1] << 16) | melhor[2], "framerate": (1 << 32) | 30}


def perfil_ini(nome):
    enc = "nvenc" if config.tem_gpu_nvidia() else "x264"
    return f"""[General]
Name={nome}

[Output]
Mode=Simple
FilenameFormatting=%CCYY-%MM-%DD %hh-%mm-%ss

[SimpleOutput]
FilePath={VIDEOS}
RecFormat2=hybrid_mp4
RecQuality=HQ
RecEncoder={enc}
ABitrate=192
RecAudioEncoder=aac

[Video]
BaseCX={LARGURA}
BaseCY={ALTURA}
OutputCX={LARGURA}
OutputCY={ALTURA}
FPSType=1
FPSInt=30
ScaleType=bicubic
ColorFormat=NV12
ColorSpace=709
ColorRange=Partial

[Audio]
SampleRate=48000
ChannelSetup=Stereo
"""


def colecao(nome):
    def audio(n, tipo, mudo):
        return {"name": n, "uuid": str(uuid.uuid4()), "id": tipo, "versioned_id": tipo,
                "settings": {"device_id": "default"}, "mixers": 255, "volume": 1.0, "enabled": True,
                "muted": mudo, "private_settings": {}}

    cam_set = {"device_id": CFG["webcam"], "input": 0, "buffering": False}
    modo = modo_webcam(CFG["webcam"]) if CFG["webcam"] and not config.WINDOWS else None
    if modo:
        cam_set.update(modo)
    cam = {"name": "Webcam", "uuid": str(uuid.uuid4()), "id": "v4l2_input", "versioned_id": "v4l2_input",
           "settings": cam_set, "mixers": 0, "volume": 1.0, "enabled": True, "muted": False, "private_settings": {}}
    slides = {"name": "Slides", "uuid": str(uuid.uuid4()), "id": "browser_source", "versioned_id": "browser_source",
              "settings": {"url": f"{URL}/slides.html", "width": 1440, "height": 1080, "fps_custom": True, "fps": 30,
                           "reroute_audio": False, "restart_when_active": False, "shutdown": False, "css": ""},
              "mixers": 0, "enabled": True, "muted": True, "private_settings": {}}

    def item(src, i, x, y, w, h):
        return {"name": src["name"], "source_uuid": src["uuid"], "visible": True, "locked": False, "rot": 0.0,
                "pos": {"x": x, "y": y}, "scale": {"x": 1.0, "y": 1.0}, "align": 5, "bounds_type": 2,
                "bounds_align": 0, "bounds": {"x": w, "y": h}, "crop_left": 0, "crop_top": 0, "crop_right": 0,
                "crop_bottom": 0, "id": i, "group_item_backup": False}

    def cena(n, itens):
        return {"name": n, "uuid": str(uuid.uuid4()), "id": "scene", "versioned_id": "scene",
                "settings": {"id_counter": len(itens), "custom_size": False, "items": itens},
                "mixers": 0, "enabled": True, "private_settings": {}}

    if config.WINDOWS or not CFG["webcam"]:
        return colecao_tela(nome, audio, slides, item, cena)

    # slide 4:3 ocupa 1440x1080 à esquerda; webcam 16:9 no canto superior direito
    c1 = cena("Slides + câmera", [item(slides, 1, 0.0, 0.0, 1440.0, 1080.0), item(cam, 2, 1440.0, 0.0, 480.0, 270.0)])
    c2 = cena("Só câmera", [item(cam, 1, 0.0, 0.0, float(LARGURA), float(ALTURA))])
    return {"name": nome, "DesktopAudioDevice1": audio("Áudio do desktop", "pulse_output_capture", True),
            "AuxAudioDevice1": audio("Microfone", "pulse_input_capture", False),
            "sources": [c1, c2, cam, slides], "groups": [],
            "scene_order": [{"name": c1["name"]}, {"name": c2["name"]}],
            "current_scene": c1["name"], "current_program_scene": c1["name"],
            "transitions": [], "current_transition": "Fade", "transition_duration": 300,
            "quick_transitions": [], "saved_projectors": [], "preview_locked": False,
            "scaling_enabled": False, "scaling_level": 0, "scaling_off_x": 0.0, "scaling_off_y": 0.0,
            "modules": {}, "resolution": {"x": LARGURA, "y": ALTURA}}


def colecao_tela(nome, audio, slides, item, cena):
    """Sem câmera (padrão no Windows): grava a tela, uma janela ou os slides, em 1920x1080.

    "Tela" captura o monitor principal. Com um monitor só, o teleprompter aparece na gravação:
    use a cena "Janela" e escolha no OBS a janela do programa que vai demonstrar.
    """
    def fonte(n, tipo, ajustes):
        return {"name": n, "uuid": str(uuid.uuid4()), "id": tipo, "versioned_id": tipo, "settings": ajustes,
                "mixers": 0, "enabled": True, "muted": False, "private_settings": {}}

    if config.WINDOWS:
        tela = fonte("Captura de tela", "monitor_capture", {"capture_cursor": True})
        janela = fonte("Captura de janela", "window_capture", {"cursor": True, "client_area": True})
        mic = audio("Microfone", "wasapi_input_capture", False)
        desk = audio("Áudio do desktop", "wasapi_output_capture", True)
    else:
        tela = fonte("Captura de tela", "xshm_input", {"show_cursor": True})
        janela = fonte("Captura de janela", "xcomposite_input", {"show_cursor": True})
        mic = audio("Microfone", "pulse_input_capture", False)
        desk = audio("Áudio do desktop", "pulse_output_capture", True)
    cheio = (0.0, 0.0, float(LARGURA), float(ALTURA))
    # cena e fonte não podem ter o mesmo nome no OBS (cenas também são fontes)
    slides = dict(slides, name="Slide do roteiro")
    # "Slides" é a cena padrão: mostra o slide do roteiro; "Tela" e "Janela" para demonstrar
    c1 = cena("Slides", [item(slides, 1, 240.0, 0.0, 1440.0, 1080.0)])
    c2 = cena("Tela", [item(tela, 1, *cheio)])
    c3 = cena("Janela", [item(janela, 1, *cheio)])
    return {"name": nome, "DesktopAudioDevice1": desk, "AuxAudioDevice1": mic,
            "sources": [c1, c2, c3, tela, janela, slides], "groups": [],
            "scene_order": [{"name": c["name"]} for c in (c1, c2, c3)],
            "current_scene": c1["name"], "current_program_scene": c1["name"],
            "transitions": [], "current_transition": "Fade", "transition_duration": 300,
            "quick_transitions": [], "saved_projectors": [], "preview_locked": False,
            "scaling_enabled": False, "scaling_level": 0, "scaling_off_x": 0.0, "scaling_off_y": 0.0,
            "modules": {}, "resolution": {"x": LARGURA, "y": ALTURA}}


def main():
    if config.obs_rodando():
        sys.exit("Feche o OBS antes de configurar (ele sobrescreve a configuração ao sair).")
    d = config.obs_dir()
    if d.exists():
        bak = d.parent / f"{d.name}.bak-autoprompter-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copytree(d, bak)
        print(f"backup da configuração do OBS: {bak}")
    perfil, col = CFG["obs_perfil"], CFG["obs_colecao"]
    pdir = d / "basic/profiles" / slug(perfil)
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "basic.ini").write_text(perfil_ini(perfil), encoding="utf-8")
    sdir = d / "basic/scenes"
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / f"{slug(col)}.json").write_text(json.dumps(colecao(col), ensure_ascii=False, indent=2), encoding="utf-8")
    VIDEOS.mkdir(parents=True, exist_ok=True)

    wsf = d / "plugin_config/obs-websocket/config.json"
    ws = json.loads(wsf.read_text()) if wsf.is_file() else {}
    ws.update({"server_enabled": True, "auth_required": True, "server_port": ws.get("server_port", 4455),
               "alerts_enabled": ws.get("alerts_enabled", False), "first_load": False})
    if not ws.get("server_password"):
        ws["server_password"] = secrets.token_urlsafe(12)
    wsf.parent.mkdir(parents=True, exist_ok=True)
    wsf.write_text(json.dumps(ws, indent=2))

    modo = modo_webcam(CFG["webcam"]) if CFG["webcam"] else None
    print(f"perfil '{perfil}': 1920x1080 30 fps, encoder {'NVENC' if config.tem_gpu_nvidia() else 'x264'}, "
          f"gravando em {VIDEOS}")
    if config.WINDOWS or not CFG["webcam"]:
        print(f"coleção '{col}': cenas 'Slides', 'Tela' e 'Janela' (sem câmera)")
    else:
        print(f"coleção '{col}': cenas 'Slides + câmera' e 'Só câmera'; webcam {CFG['webcam']}"
              + (f" ({modo['resolution'] >> 16}x{modo['resolution'] & 0xFFFF})" if modo else " (modo padrão do OBS)"))
    print(f"obs-websocket ligado na porta {ws['server_port']} (com senha)")


if __name__ == "__main__":
    main()
