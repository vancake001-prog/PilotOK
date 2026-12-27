@echo off
title PilotOK Launcher
color 0B

:MENU
cls
echo ============================================================
echo   ____  _ _       _    ___  _  __
echo  ^|  _ \(_) ^| ___ ^| ^|_ / _ \^| ^|/ /
echo  ^| ^|_) ^| ^| ^|/ _ \^| __^| ^| ^| ^| ' /
echo  ^|  __/^| ^| ^| (_) ^| ^|_^| ^|_^| ^| . \
echo  ^|_^|   ^|_^|_^|\___/ \__^|\___/^|_^|\_\   v1.1.1
echo ============================================================
echo   Playerok Seller Assistant (Telegram / AppStore / AI)
echo ------------------------------------------------------------
echo   [1] Start PilotOK
echo   [2] Setup / Update dependencies
echo   [3] Run plugin tests
echo   [4] Exit
echo ============================================================
echo.
choice /c 1234 /n /m "Press 1, 2, 3 or 4: "
if errorlevel 4 exit /b 0
if errorlevel 3 goto TESTS
if errorlevel 2 goto SETUP
if errorlevel 1 goto START
goto MENU

:SETUP
call setup.bat
goto MENU

:TESTS
cls
echo Running plugin tests...
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] .venv not found. Running setup first...
    call setup.bat
)
call .venv\Scripts\activate.bat
python -m unittest test_desk.py -v
echo.
pause
goto MENU

:START
cls
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] .venv not found. Running setup first...
    call setup.bat
)
if not exist "app.py" (
    echo ============================================================
    echo [INFO] Environment is ready, but app.py was not found here.
    echo.
    echo Next steps:
    echo   1. Copy plbot/, plugins/, tgbot/, start.bat, setup.bat
    echo      into your PilotOK 1.2.15 folder next to app.py.
    echo   2. Run start.bat there and press [1].
    echo ============================================================
    echo.
    pause
    goto MENU
)
call .venv\Scripts\activate.bat
echo Starting PilotOK...
python app.py
echo.
echo [INFO] PilotOK stopped.
pause
goto MENU
