$ErrorActionPreference = "SilentlyContinue"
try { Stop-ScheduledTask -TaskName "QUANT PILOT - 24x7 Local AI" -ErrorAction SilentlyContinue } catch {}
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$localTools = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\tools\llama.cpp"
$expectedLlama = Join-Path $localTools "llama-server.exe"
$processes = Get-CimInstance Win32_Process
foreach ($processInfo in $processes) {
    $cmd = [string]$processInfo.CommandLine
    $exe = [string]$processInfo.ExecutablePath
    $isBackend = ($cmd -match "uvicorn.*main:app") -and ($cmd -match [regex]::Escape($root))
    $isWorker = ($cmd -match "stream_ingest[.]py") -and ($cmd -match [regex]::Escape($root))
    $isLlama = ($exe -ieq $expectedLlama) -and ($cmd -match "qwen3-vl-2b")
    if ($isBackend -or $isWorker -or $isLlama) {
        try { & taskkill.exe /PID ([int]$processInfo.ProcessId) /T /F | Out-Null; Write-Host "Stopped QUANT PILOT process PID $($processInfo.ProcessId)." } catch {}
    }
}
Write-Host "QUANT PILOT watchdog, backend, feed workers and its Qwen server stopped. Other applications were left running."
