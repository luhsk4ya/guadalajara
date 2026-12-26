@echo off
cd /d "%~dp0"

if not exist ".venv\scripts\python.exe" (
    echo creating virtual environment...
    where py >nul 2>nul && (
        py -3.12 -m venv .venv 2>nul || python -m venv .venv
    ) || (
        python -m venv .venv
    )
    if not exist ".venv\scripts\python.exe" (
        echo error: python 3.12 not found.
        pause
        exit /b 1
    )
)

echo installing dependencies...
.venv\scripts\python.exe -m pip install --upgrade pip
.venv\scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo error: failed to install dependencies.
    pause
    exit /b 1
)

echo building guadalajara.exe...
.venv\scripts\pyinstaller.exe --noconfirm --clean guadalajara.spec
if errorlevel 1 (
    echo error: build failed.
    pause
    exit /b 1
)

if exist "guadalajara.exe" del /f /q "guadalajara.exe"
if exist "_internal" rmdir /s /q "_internal"
move /y "dist\guadalajara\guadalajara.exe" "guadalajara.exe"
move /y "dist\guadalajara\_internal" "_internal"
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

echo done: guadalajara.exe is ready.
pause
