@echo off
chcp 65001 >nul
title PilotOK

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python не найден. Установите Python 3.12 и отметьте "Add Python to PATH".
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Создаю виртуальное окружение .venv...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
if exist "requirements.txt" (
    echo Устанавливаю/проверяю зависимости...
    python -m pip install --upgrade pip >nul
    pip install -r requirements.txt
)

if not exist "app.py" (
    echo [INFO] Файлы плагинов готовы. Скопируйте их в папку с app.py базового PilotOK 1.2.15 и запустите start.bat там.
    pause
    exit /b 0
)

echo Запускаю PilotOK...
python app.py
pause
