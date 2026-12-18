$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Backend = Join-Path $Root "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Backend virtual environment missing. Run the installer first." }

# The mobile companion requires a private Windows network profile. Elevate only to add a
# firewall rule scoped to the local subnet; do not port-forward or expose the backend publicly.
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',"`"$PSCommandPath`"")
    exit
}
$profiles = @(Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Private' })
if ($profiles.Count -eq 0) { throw "Set your trusted home Wi-Fi network profile to Private in Windows Settings, then rerun. Public/Guest networks are not allowed." }
$ipv4 = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -notmatch '^(127\.|169\.254\.)' -and $_.PrefixOrigin -ne 'WellKnown'
} | Select-Object -ExpandProperty IPAddress -Unique)
if ($ipv4.Count -eq 0) { throw "No private LAN IPv4 address found. Connect the PC to your home Wi-Fi/Ethernet first." }

$ruleName = 'QUANT PILOT Dashboard Private LAN (TCP 8000)'
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -RemoteAddress LocalSubnet -Profile Private | Out-Null

$env:QP_AI_PROVIDER = 'LOCAL'
$env:QP_OLLAMA_URL = 'http://127.0.0.1:8080'
$env:QP_LLAMACPP_URL = 'http://127.0.0.1:8080'
$env:QP_VISION_MODEL = 'qwen3-vl-2b'
$env:QP_WHISPER_MODEL = 'base'
$env:QP_WHISPER_DEVICE = 'cpu'
$env:QP_WHISPER_COMPUTE_TYPE = 'int8'
$env:QP_WHISPER_CPU_THREADS = '2'
$env:QUANT_PILOT_API_BASE = 'http://127.0.0.1:8000'
$env:QP_LOCAL_RUNTIME = 'llama.cpp'
$listener = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
if ($listener.Count -gt 0) { throw "Port 8000 is already in use. Stop QUANT PILOT first, then retry." }
$tools = Join-Path $env:LOCALAPPDATA 'QUANT-PILOT\tools'
$llamaExe = Join-Path $tools 'llama.cpp\llama-server.exe'
$modelDir = Join-Path $tools 'models\qwen3-vl-2b'
$modelFile = Join-Path $modelDir 'Qwen3VL-2B-Instruct-Q4_K_M.gguf'
$mmprojFile = Join-Path $modelDir 'mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf'
if (-not (Test-Path $llamaExe) -or -not (Test-Path $modelFile) -or -not (Test-Path $mmprojFile)) { throw 'Local llama.cpp/Qwen files are missing; run INSTALL_QUANT_PILOT.bat first.' }
$visionReady = $false
try { Invoke-RestMethod 'http://127.0.0.1:8080/v1/models' -TimeoutSec 3 | Out-Null; $visionReady = $true } catch {}
if (-not $visionReady) {
    $llamaArgs = @('-m', ('"' + $modelFile + '"'), '--mmproj', ('"' + $mmprojFile + '"'), '--host', '127.0.0.1', '--port', '8080', '--alias', 'qwen3-vl-2b', '-t', '2', '-c', '2048', '-np', '1', '-ngl', '0', '--no-mmproj-offload')
    Start-Process -FilePath $llamaExe -ArgumentList $llamaArgs -WorkingDirectory (Split-Path $llamaExe -Parent) -WindowStyle Hidden
    $deadline = (Get-Date).AddMinutes(5)
    do { Start-Sleep -Seconds 3; try { Invoke-RestMethod 'http://127.0.0.1:8080/v1/models' -TimeoutSec 3 | Out-Null; $visionReady = $true } catch {} } while (-not $visionReady -and (Get-Date) -lt $deadline)
}
if (-not $visionReady) { throw 'Local llama.cpp vision model did not become ready; phone monitoring was not started.' }
Write-Host ''
Write-Host 'QUANT PILOT phone-monitor access:' -ForegroundColor Green
foreach ($ip in $ipv4) { Write-Host "  http://${ip}:8000" -ForegroundColor Cyan }
Write-Host 'Enter one of these addresses in the QUANT PILOT Android Monitor app.'
Write-Host 'Firewall is Private-profile + LocalSubnet only. Do not use Public Wi-Fi or router port forwarding.'
Push-Location $Backend
try { & $Python -m uvicorn main:app --host 0.0.0.0 --port 8000 --log-level info }
finally { Pop-Location }
