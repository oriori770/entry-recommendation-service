@echo off
cd /d "%~dp0"

if not exist "venv\Scripts\activate.bat" (
    echo venv not found in %~dp0
    exit /b 1
)

call "venv\Scripts\activate.bat"
uvicorn app.main:app --reload --port 8001
