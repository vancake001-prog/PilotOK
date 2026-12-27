@echo off
chcp 65001 >nul
title PilotOK - Остановка
cd /d "%~dp0"

powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*bot.py*' }; if ($p) { $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Write-Host ''; Write-Host '  [OK] PilotOK остановлен.' } else { Write-Host ''; Write-Host '  PilotOK сейчас не запущен (тихий режим).' }"

echo.
echo   Если бот запущен через Start.bat - просто закройте его окно.
echo.
pause
