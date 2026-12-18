$ErrorActionPreference = "Continue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
$Tools = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\tools"
$LlamaDir = Join-Path $Tools "llama.cpp"
$LlamaExe = Join-Path $LlamaDir "llama-server.exe"
$ModelDir = Join-Path $Tools "models\qwen3-vl-2b"
$Model = Join-Path $ModelDir "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
$MMProj = Join-Path $ModelDir "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
$LogDir = Join-Path $Backend "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir "watchdog.log"
$OutLog = Join-Path $LogDir "backend.stdout.log"
$ErrLog = Join-Path $LogDir "backend.stderr.log"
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
function Log([string]$Message) { Add-Content -Path $Log -Value ((Get-Date -Format o) + " " + $Message) }
function Test-LlamaReady {
    try { Invoke-RestMethod "http://127.0.0.1:8080/v1/models" -TimeoutSec 4 | Out-Null; return $true } catch { return $false }
}
function Test-BackendReady {
    try { $health=Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 4; return [bool]$health.ok } catch { return $false }
}
function Stop-KnownLlamaProcesses {
    $stopped = $false
    foreach ($processInfo in (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
        if (([string]$processInfo.ExecutablePath -ieq $LlamaExe) -and ([string]$processInfo.CommandLine -match [regex]::Escape($Model))) {
            try { & taskkill.exe /PID ([int]$processInfo.ProcessId) /T /F | Out-Null; $stopped = $true; Log "Restarted hung QUANT PILOT llama.cpp PID $($processInfo.ProcessId)." } catch {}
        }
    }
    return $stopped
}
function Start-Llama {
    if (-not (Test-Path $LlamaExe) -or -not (Test-Path $Model) -or -not (Test-Path $MMProj)) { Log "Model/runtime files missing; waiting for installer."; return }
    $listeners=@(Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0) {
        if (Stop-KnownLlamaProcesses) { Start-Sleep -Seconds 2; $listeners=@(Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue) }
        if ($listeners.Count -gt 0) { Log "Port 8080 is occupied by a process not positively identified as this Qwen server; not killing it."; return }
    }
    $args=@("-m",('"'+$Model+'"'),"--mmproj",('"'+$MMProj+'"'),"--host","127.0.0.1","--port","8080","--alias","qwen3-vl-2b","-t","2","-c","4096","-np","1","-ngl","0","--no-mmproj-offload")
    try { $proc=Start-Process -FilePath $LlamaExe -ArgumentList $args -WorkingDirectory $LlamaDir -WindowStyle Hidden -PassThru; try{$proc.PriorityClass="BelowNormal"}catch{}; Log "Started llama.cpp PID $($proc.Id)." } catch { Log "llama.cpp start failed: $($_.Exception.Message)" }
}
function Stop-KnownBackendProcesses {
    $stopped = $false
    foreach ($processInfo in (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
        $cmd = [string]$processInfo.CommandLine
        if (($cmd -match "uvicorn.*main:app") -and ($cmd -match [regex]::Escape($Backend))) {
            try { & taskkill.exe /PID ([int]$processInfo.ProcessId) /T /F | Out-Null; $stopped = $true; Log "Restarted hung QUANT PILOT backend PID $($processInfo.ProcessId)." } catch {}
        }
    }
    return $stopped
}
function Start-Backend {
    if (-not (Test-Path $Python)) { Log "Backend Python is missing."; return }
    $listeners=@(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0) {
        if (Stop-KnownBackendProcesses) { Start-Sleep -Seconds 2; $listeners=@(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) }
        if ($listeners.Count -gt 0) { Log "Port 8000 is occupied by a process not positively identified as this backend; not killing it."; return }
    }
    try { $proc=Start-Process -FilePath $Python -ArgumentList @("-m","uvicorn","main:app","--app-dir",('"'+$Backend+'"'),"--host","127.0.0.1","--port","8000","--log-level","info") -WorkingDirectory $Backend -WindowStyle Hidden -PassThru -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog; try{$proc.PriorityClass="BelowNormal"}catch{}; Log "Started backend PID $($proc.Id)." } catch { Log "Backend start failed: $($_.Exception.Message)" }
}
Log "QUANT PILOT watchdog started. It runs while the Windows user session is active and the PC is awake."
while ($true) {
    try {
        if (-not (Test-LlamaReady)) { Start-Llama }
        if (Test-LlamaReady) {
            if (-not (Test-BackendReady)) { Start-Backend }
        } else { Log "Local Qwen not ready; backend start is deferred so no trade review runs without vision." }
    } catch { Log "Watchdog cycle error: $($_.Exception.Message)" }
    Start-Sleep -Seconds 15
}
