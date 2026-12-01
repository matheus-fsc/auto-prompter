#!/usr/bin/env bash
# Atalho: sobe servidor, segue a voz, OBS e abre o teleprompter. Opções: veja python3 iniciar.py -h
exec python3 -I "$(dirname "$(readlink -f "$0")")/iniciar.py" "$@"
