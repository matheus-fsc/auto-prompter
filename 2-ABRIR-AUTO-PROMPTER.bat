@echo off
rem Abre o Auto Prompter sem deixar terminal aberto (servidor, voz, OBS e teleprompter).
cd /d "%~dp0"
if exist "%~dp0python\pythonw.exe" (
  start "" "%~dp0python\pythonw.exe" iniciar.py --janela
) else (
  call "%~dp0iniciar.bat" --janela
)
