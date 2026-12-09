@echo off
rem Troca o endereco e o token da GPU remota (quando o endereco mudar).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0configurar.ps1" -SoGpu
