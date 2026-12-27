@echo off
title PilotOK

set "PY="
where py >nul 2>nul && py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && python --version >nul 2>nul && set "PY=python"
)

if not defined PY (
    echo [ERROR] Python 3.12 not found.
    echo Install Python from https://www.python.org/downloads/
    echo Check "Add python.exe to PATH" during installation.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment .venv...
    %PY% -m venv .venv
)

call .venv\Scripts\activate.bat
if exist "requirements.txt" (
    echo Installing dependencies...
    python -m pip install --upgrade pip >nul
    pip install -r requirements.txt
)

if not exist "app.py" (
    echo [INFO] Plugin files are ready.
    echo Copy these files into your PilotOK 1.2.15 folder next to app.py and run start.bat there.
    pause
    exit /b 0
)

echo Starting PilotOK...
python app.py
pause
