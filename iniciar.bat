@echo off
rem Abre o Auto Prompter: servidor, segue a voz, OBS e teleprompter. Aceita --janela, --sem-obs, --status, --parar.
cd /d "%~dp0"
call "%~dp0_python.bat"
if not exist "%PY%" (
  echo Rode primeiro o instalar.bat
  pause
  exit /b 1
)
"%PY%" iniciar.py %*
if errorlevel 1 pause
