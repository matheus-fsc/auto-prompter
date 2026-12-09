@echo off
rem Exporta o video editado. Uso: exportar.bat  (ou exportar.bat --parte "Nome da parte")
cd /d "%~dp0"
call "%~dp0_python.bat"
echo Exportando o video editado. Pode levar alguns minutos...
"%PY%" editar.py %*
echo.
echo O video fica na pasta Videos\AutoPrompter.
pause
