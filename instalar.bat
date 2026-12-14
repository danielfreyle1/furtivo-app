@echo off
REM Instala la app la primera vez (o actualiza dependencias)
cd /d "%~dp0"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt
python -m scripts.crear_base
echo.
echo Listo. Para abrir la app usa iniciar.bat
pause
