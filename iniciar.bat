@echo off
REM Abre la app en http://localhost:8000
cd /d "%~dp0"
call .venv\Scripts\activate
python -m scripts.crear_base
start "" http://localhost:8000
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
