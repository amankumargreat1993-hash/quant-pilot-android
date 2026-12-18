@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0UPDATE_QUANT_PILOT_WINDOWS.ps1"
set "QP_EXIT=%ERRORLEVEL%"
if not "%QP_EXIT%"=="0" (
  echo.
  echo QUANT PILOT update failed with exit code %QP_EXIT%. See the diagnostic log path above.
  pause
)
exit /b %QP_EXIT%
