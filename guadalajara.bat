@echo off
cd /d "%~dp0"

if exist "guadalajara.exe" (
    start "" "guadalajara.exe" %*
    exit /b 0
)

if not exist ".venv\scripts\pythonw.exe" (
    echo .venv environment not found in "%~dp0".
    echo run compile.bat first, or install manually with:
    echo     python -m venv .venv
    echo     .venv\scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

start "guadalajara" ".venv\scripts\pythonw.exe" app.py %*
