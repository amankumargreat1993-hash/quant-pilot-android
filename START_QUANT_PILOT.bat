@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\register_autostart.ps1"
if errorlevel 1 exit /b %ERRORLEVEL%
timeout /t 8 /nobreak >nul
start "" http://127.0.0.1:8000
