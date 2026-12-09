@echo off
rem Instala o Auto Prompter no Windows (chama o install.ps1 sem mexer na politica de execucao).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
pause
