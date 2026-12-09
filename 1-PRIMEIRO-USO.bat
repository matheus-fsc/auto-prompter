@echo off
rem Primeiro uso da versao portatil: token da GPU remota e cenas do OBS.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0configurar.ps1"
