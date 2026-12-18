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
$reuseExistingBackend = $false
if ($existingListener.Count -gt 0) {
    # A login watchdog or a previous manual start may already own the backend.
    # Reuse it only when its health response identifies this QUANT PILOT build.
    $existingHealth = $null
    try { $existingHealth = Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 4 } catch {}
    if ($existingHealth -and $existingHealth.ok -eq $true -and
        ([string]$existingHealth.version -like "6.0.0-auto-execution*") -and
        $existingHealth.manual_trade_approval_required -eq $false) {
        $reuseExistingBackend = $true
        $owners = ($existingListener | Select-Object -ExpandProperty OwningProcess -Unique) -join ", "
        Write-Host "QUANT PILOT is already running on port 8000 (PID $owners). Reusing the existing backend; no duplicate server will be started."
    } else {
        $ownerIds = @($existingListener | Select-Object -ExpandProperty OwningProcess -Unique)
        $ownerDetails = @()
        foreach ($ownerId in $ownerIds) {
            $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $ownerId" -ErrorAction SilentlyContinue
            if ($processInfo) { $ownerDetails += "PID $ownerId ($($processInfo.Name)): $($processInfo.CommandLine)" }
        }
        $owners = $ownerIds -join ", "
        $details = if ($ownerDetails.Count) { $ownerDetails -join [Environment]::NewLine } else { "Process details unavailable." }
        throw "Port 8000 is occupied by a service that did not identify itself as this QUANT PILOT build. PID(s): $owners. $details No process was terminated; stop only the identified application if you intend to free the port."
    }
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
if ($reuseExistingBackend) {
    Write-Host "QUANT PILOT backend and local vision service are already running. Dashboard: http://127.0.0.1:8000"
    try { Start-Process -FilePath "http://127.0.0.1:8000" } catch { Write-Warning "Could not open the browser automatically: $($_.Exception.Message)" }
    return
}
Push-Location $Backend
try { & $Python -m uvicorn main:app --app-dir "$Backend" --host 127.0.0.1 --port 8000 --log-level info }
finally { Pop-Location }
