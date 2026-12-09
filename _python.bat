@echo off
rem Define PY: o Python embutido do instalador ou o do .venv (instalar.bat).
if exist "%~dp0python\python.exe" (set "PY=%~dp0python\python.exe") else (set "PY=%~dp0.venv\Scripts\python.exe")
set PYTHONUTF8=1
