@echo off
rem Escolhe um roteiro .md e importa.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0importar.ps1"
