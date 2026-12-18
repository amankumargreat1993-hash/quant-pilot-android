$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
$Tools = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\tools"
$LlamaDir = Join-Path $Tools "llama.cpp"
$LlamaExe = Join-Path $LlamaDir "llama-server.exe"
$ModelDir = Join-Path $Tools "models\qwen3-vl-2b"
$Model = Join-Path $ModelDir "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
$MMProj = Join-Path $ModelDir "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
if (-not (Test-Path $Python)) { throw "Backend virtual environment missing. Run the Windows installer first." }
if (-not (Test-Path $LlamaExe) -or -not (Test-Path $Model) -or -not (Test-Path $MMProj)) { throw "llama.cpp runtime or Qwen model files missing. Run INSTALL_QUANT_PILOT.bat first." }
$env:QP_AI_PROVIDER = "LOCAL"
$env:QP_LLAMACPP_URL = "http://127.0.0.1:8080"
$env:QP_OLLAMA_URL = "http://127.0.0.1:8080"
$env:QP_VISION_MODEL = "qwen3-vl-2b"
$env:QP_WHISPER_MODEL = "base"
$env:QP_WHISPER_DEVICE = "cpu"
$env:QP_WHISPER_COMPUTE_TYPE = "int8"
$env:QP_WHISPER_CPU_THREADS = "1"
$env:QUANT_PILOT_API_BASE = "http://127.0.0.1:8000"
$env:QP_LOCAL_RUNTIME = "llama.cpp"
$existingListener = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
if ($existingListener.Count -gt 0) {
    $owners = ($existingListener | Select-Object -ExpandProperty OwningProcess -Unique) -join ", "
    throw "Port 8000 is already in use by PID(s) $owners. Check scripts\stop_windows.ps1; unrelated processes will not be killed."
}
$visionReady = $false
try { Invoke-RestMethod "http://127.0.0.1:8080/v1/models" -TimeoutSec 3 | Out-Null; $visionReady = $true } catch {}
if (-not $visionReady) {
    $arguments = @("-m", ('"' + $Model + '"'), "--mmproj", ('"' + $MMProj + '"'), "--host", "127.0.0.1", "--port", "8080", "--alias", "qwen3-vl-2b", "-t", "2", "-c", "4096", "-np", "1", "-ngl", "0", "--no-mmproj-offload")
    Start-Process -FilePath $LlamaExe -ArgumentList $arguments -WorkingDirectory $LlamaDir -WindowStyle Hidden
    $deadline = (Get-Date).AddMinutes(5)
    do { Start-Sleep -Seconds 3; try { Invoke-RestMethod "http://127.0.0.1:8080/v1/models" -TimeoutSec 3 | Out-Null; $visionReady = $true } catch {} } while (-not $visionReady -and (Get-Date) -lt $deadline)
}
if (-not $visionReady) { throw "Local llama.cpp vision model is not ready. Check memory and model files; do not trade on stale AI output." }
Push-Location $Backend
try { & $Python -m uvicorn main:app --app-dir "$Backend" --host 127.0.0.1 --port 8000 --log-level info }
finally { Pop-Location }
@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0INSTALL_QUANT_PILOT_WINDOWS.ps1"
set "QP_EXIT=%ERRORLEVEL%"
echo.
if not "%QP_EXIT%"=="0" echo Setup failed with exit code %QP_EXIT%. Read the error above.
pause
exit /b %QP_EXIT%
