#!/usr/bin/env bash
# Instala as dependências do Auto Prompter.
#
#   ./install.sh               instala o que falta (pergunta antes de usar sudo)
#   ./install.sh -y            não pergunta
#   ./install.sh --sem-sistema pula os pacotes do sistema (só cria o .venv e baixa o modelo)
#   ./install.sh --cpu         não instala as bibliotecas CUDA (força o modo CPU)
#   ./install.sh --sem-obs     não configura o OBS no final
#
# O que faz:
#   1. pacotes do sistema que faltarem: ffmpeg, OBS Studio, poppler (pdftotext/pdftoppm),
#      v4l-utils, parec (PulseAudio/PipeWire), Chromium (se não houver Chrome/Chromium/Brave)
#   2. .venv com faster-whisper (Python 3.10 a 3.12; usa o uv se existir)
#   3. bibliotecas CUDA via pip, se houver GPU NVIDIA
#   4. baixa o modelo do Whisper
#   5. cria o perfil e as cenas no OBS (configurar_obs.py)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

SIM=0; SISTEMA=1; CPU=0; OBS=1
for a in "$@"; do
  case "$a" in
    -y|--sim) SIM=1 ;;
    --sem-sistema) SISTEMA=0 ;;
    --cpu) CPU=1 ;;
    --sem-obs) OBS=0 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "opção desconhecida: $a"; exit 1 ;;
  esac
done

passo() { printf '\n==> %s\n' "$*"; }
aviso() { printf '    AVISO: %s\n' "$*"; }
tem() { command -v "$1" >/dev/null 2>&1; }
confirma() {
  [ "$SIM" = 1 ] && return 0
  read -r -p "    $1 [s/N] " r
  [[ "$r" =~ ^[sSyY] ]]
}

[ "$(uname -s)" = "Linux" ] || { echo "O Auto Prompter funciona só no Linux."; exit 1; }

# 1. pacotes do sistema ------------------------------------------------------------
if [ "$SISTEMA" = 1 ]; then
  passo "Pacotes do sistema"
  if tem pacman; then PM=pacman
  elif tem apt-get; then PM=apt
  elif tem dnf; then PM=dnf
  elif tem zypper; then PM=zypper
  else PM=""; fi

  declare -A PKG
  case "$PM" in
    pacman) PKG=([ffmpeg]=ffmpeg [obs]=obs-studio [pdftotext]=poppler [v4l2-ctl]=v4l-utils [parec]=libpulse [navegador]=chromium [python3]=python) ;;
    apt)    PKG=([ffmpeg]=ffmpeg [obs]=obs-studio [pdftotext]=poppler-utils [v4l2-ctl]=v4l-utils [parec]=pulseaudio-utils [navegador]=chromium [python3]=python3-venv) ;;
    dnf)    PKG=([ffmpeg]=ffmpeg [obs]=obs-studio [pdftotext]=poppler-utils [v4l2-ctl]=v4l-utils [parec]=pulseaudio-utils [navegador]=chromium [python3]=python3) ;;
    zypper) PKG=([ffmpeg]=ffmpeg [obs]=obs-studio [pdftotext]=poppler-tools [v4l2-ctl]=v4l-utils [parec]=pulseaudio-utils [navegador]=chromium [python3]=python3) ;;
  esac

  faltam=()
  for cmd in ffmpeg obs pdftotext v4l2-ctl parec python3; do
    if ! tem "$cmd"; then
      if [ "$cmd" = obs ] && tem flatpak && flatpak info com.obsproject.Studio >/dev/null 2>&1; then continue; fi
      faltam+=("$cmd")
    fi
  done
  if ! tem google-chrome-stable && ! tem google-chrome && ! tem chromium && ! tem chromium-browser && ! tem brave && ! tem brave-browser; then
    faltam+=(navegador)
  fi

  if [ ${#faltam[@]} -eq 0 ]; then
    echo "    tudo instalado"
  elif [ -z "$PM" ]; then
    aviso "gerenciador de pacotes não reconhecido; instale manualmente: ${faltam[*]}"
  else
    pkgs=(); for c in "${faltam[@]}"; do pkgs+=("${PKG[$c]}"); done
    case "$PM" in
      pacman) cmd=(sudo pacman -S --needed "${pkgs[@]}") ;;
      apt)    cmd=(sudo apt-get install -y "${pkgs[@]}") ;;
      dnf)    cmd=(sudo dnf install -y "${pkgs[@]}") ;;
      zypper) cmd=(sudo zypper install -y "${pkgs[@]}") ;;
    esac
    echo "    faltam: ${faltam[*]}"
    echo "    comando: ${cmd[*]}"
    if confirma "Instalar agora?"; then
      [ "$PM" = apt ] && sudo apt-get update
      "${cmd[@]}"
      [ "$PM" = dnf ] && ! tem ffmpeg && aviso "no Fedora o ffmpeg completo vem do RPM Fusion"
    else
      aviso "instale depois: ${cmd[*]}"
    fi
  fi
fi

# 2. venv com faster-whisper -------------------------------------------------------
passo "Ambiente Python do reconhecimento de voz (.venv)"
if [ ! -x .venv/bin/python ]; then
  if tem uv; then
    uv venv --python 3.12 .venv
  else
    PY=""
    for v in python3.12 python3.11 python3.10; do tem "$v" && { PY=$v; break; }; done
    if [ -z "$PY" ]; then
      ver=$(python3 -c 'import sys; print(sys.version_info[1])')
      if [ "$ver" -ge 10 ] && [ "$ver" -le 12 ]; then PY=python3
      else
        echo "    Precisa de Python 3.10 a 3.12 (o faster-whisper ainda não tem pacote para 3.$ver)."
        echo "    Instale o uv (https://docs.astral.sh/uv/) e rode este script de novo:"
        echo "      curl -LsSf https://astral.sh/uv/install.sh | sh"
        exit 1
      fi
    fi
    "$PY" -m venv .venv
  fi
fi
pip_install() {
  if tem uv; then uv pip install --python .venv/bin/python "$@"; else .venv/bin/pip install -q "$@"; fi
}
pip_install -r requirements.txt

# 3. CUDA via pip ------------------------------------------------------------------
if [ "$CPU" = 0 ] && tem nvidia-smi && nvidia-smi -L >/dev/null 2>&1; then
  passo "GPU NVIDIA encontrada: instalando bibliotecas CUDA no .venv"
  pip_install -r requirements-gpu.txt
else
  passo "Sem GPU NVIDIA (ou --cpu): o reconhecimento vai rodar na CPU com o modelo small"
  if [ "$CPU" = 1 ] && [ ! -f config.local.json ]; then echo '{"dispositivo": "cpu"}' > config.local.json; fi
fi

# 4. modelo ------------------------------------------------------------------------
passo "Baixando o modelo do Whisper (uma vez só)"
.venv/bin/python - <<'PY'
import sys
sys.path.insert(0, ".")
import config
from faster_whisper.utils import download_model
nome, dev, _ = config.modelo()
download_model(nome)
print(f"    modelo {nome} pronto ({dev})")
PY

# 5. OBS ---------------------------------------------------------------------------
if [ "$OBS" = 1 ]; then
  passo "OBS"
  if pgrep -x obs >/dev/null; then
    aviso "feche o OBS e rode: python3 configurar_obs.py"
  elif tem obs || { tem flatpak && flatpak info com.obsproject.Studio >/dev/null 2>&1; }; then
    if confirma "Criar o perfil e as cenas do Auto Prompter no OBS (faz backup antes)?"; then
      python3 -I configurar_obs.py
    else
      echo "    depois, rode: python3 configurar_obs.py"
    fi
  else
    aviso "OBS não encontrado"
  fi
fi

passo "Pronto"
cat <<'FIM'
    Próximos passos:
      1. Importe o roteiro:
           python3 preparar.py pdf SEU_ROTEIRO.pdf          (Beamer com notas)
           python3 preparar.py texto exemplos/roteiro-exemplo.md   (para testar)
      2. Abra tudo:  ./iniciar.sh
      3. No teleprompter, aperte ? para ver os atalhos.
FIM
