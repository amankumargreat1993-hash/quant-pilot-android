@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0INSTALL_QUANT_PILOT_WINDOWS.ps1"
set "QP_EXIT=%ERRORLEVEL%"
echo.
if not "%QP_EXIT%"=="0" echo Setup failed with exit code %QP_EXIT%. Read the error above.
pause
exit /b %QP_EXIT%
