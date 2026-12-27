@echo off
title PilotOK - Setup
color 0B
cls
echo ============================================================
echo   ____  _ _       _    ___  _  __
echo  ^|  _ \(_) ^| ___ ^| ^|_ / _ \^| ^|/ /
echo  ^| ^|_) ^| ^| ^|/ _ \^| __^| ^| ^| ^| ' /
echo  ^|  __/^| ^| ^| (_) ^| ^|_^| ^|_^| ^| . \
echo  ^|_^|   ^|_^|_^|\___/ \__^|\___/^|_^|\_\   SETUP
echo ============================================================
echo.

set "PY="
where py >nul 2>nul && py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && python --version >nul 2>nul && set "PY=python"
)

if not defined PY (
    echo [ERROR] Python 3.12 not found.
    echo Download: https://www.python.org/downloads/
    echo Check "Add python.exe to PATH" during installation.
    echo.
    pause
    exit /b 1
)

echo [1/2] Checking virtual environment .venv...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv
        pause
        exit /b 1
    )
    echo       Created .venv successfully.
) else (
    echo       .venv already exists.
)

echo [2/2] Installing / updating packages...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip -q
pip install -r requirements.txt -q
if errorlevel 1 (
    echo [ERROR] Failed to install packages from requirements.txt
    pause
    exit /b 1
)

echo.
echo [OK] Setup complete! Run start.bat to launch PilotOK.
echo.
pause
