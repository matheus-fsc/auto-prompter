@echo off
rem Importa o roteiro. Uso: preparar.bat texto meu-roteiro.md
cd /d "%~dp0"
call "%~dp0_python.bat"
"%PY%" preparar.py %*
if errorlevel 1 pause
