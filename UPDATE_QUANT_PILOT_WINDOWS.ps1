# Fast in-place source updater for an already-installed QUANT PILOT Windows PC.
# Preserves .env, broker secrets, model cache, venv, catalogue, settings and trade DB.
$ErrorActionPreference = "Stop"
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$Repo = Join-Path $env:USERPROFILE "QUANT-PILOT-WINDOWS"
$VenvPython = Join-Path $Repo "backend\.venv\Scripts\python.exe"
$EnvFile = Join-Path $Repo "backend\.env"
$TaskName = "QUANT PILOT - 24x7 Local AI"
$Tools = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\tools"
$Logs = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$UpdateLog = Join-Path $Logs "fast-multistream-update.txt"

function Write-Update([string]$Message) {
    $line = "$(Get-Date -Format o) $Message"
    Write-Host $Message
    Add-Content -LiteralPath $UpdateLog -Value $line -Encoding UTF8
}

$script:UpdateBackupReady = $false
$script:UpdateBackup = Join-Path $env:TEMP ("QUANT-PILOT-source-rollback-" + (Get-Date -Format "yyyyMMdd-HHmmss"))

function Restore-PreviousSource {
    if (-not $script:UpdateBackupReady -or -not (Test-Path -LiteralPath $script:UpdateBackup -PathType Container)) { return }
    Write-Host "Update validation failed. Restoring the previous QUANT PILOT source..."
    try { Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue } catch {}
    $restoreLog = Join-Path $Logs "fast-multistream-rollback.txt"
    $restoreArgs = @(
        $script:UpdateBackup, $Repo, "/E", "/PURGE", "/COPY:DAT", "/DCOPY:DAT", "/R:1", "/W:1", "/NFL", "/NDL", "/NP",
        "/XD", ".git", "__pycache__", ".venv", "venv", ".gradle", "build", "node_modules",
        "/XF", ".env", ".multi_stream_secret", ".mt5_bridge_secret", ".multi_stream_channels.json", ".multi_stream_settings.json",
        ".youtube_channels.json", ".youtube_live_discovery.json", "*.sqlite", "*.sqlite3", "*.db", "*.log", "*.bak", "*.pyc", "*.pyo", "*.jks", "*.keystore"
    )
    & robocopy @restoreArgs "/LOG:$restoreLog" | Out-Null
    $restoreCode = $LASTEXITCODE
    if ($restoreCode -lt 8) {
        $registerOld = Join-Path $Repo "scripts\register_autostart.ps1"
        if (Test-Path -LiteralPath $registerOld -PathType Leaf) {
            try { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $registerOld | Out-Null } catch {}
        }
        Write-Host "Previous source restored (robocopy $restoreCode). Runtime data and local models were preserved."
    } else {
        Write-Host "AUTOMATIC ROLLBACK COPY FAILED (robocopy $restoreCode). Backup retained at $script:UpdateBackup"
    }
}

trap {
    $failure = $_
    try { Restore-PreviousSource } catch { Write-Host "Rollback reported: $($_.Exception.Message)" }
    Write-Host "Fast update stopped: $($failure.Exception.Message)"
    exit 1
}

if (-not (Test-Path -LiteralPath $Repo -PathType Container)) {
    throw "Existing project folder not found: $Repo. Run INSTALL_QUANT_PILOT.bat for the first installation."
}
if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf) -or -not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
    throw "Existing backend environment is incomplete. Run INSTALL_QUANT_PILOT.bat once before using this fast updater."
}

Write-Update "QUANT PILOT fast update: reusing existing Python environment and local model cache."
# Keep a source-only rollback snapshot before touching the installed checkout.
$backupLog = Join-Path $Logs "fast-multistream-backup.txt"
$backupArgs = @(
    $Repo, $script:UpdateBackup, "/E", "/COPY:DAT", "/DCOPY:DAT", "/R:1", "/W:1", "/NFL", "/NDL", "/NP",
    "/XD", ".git", "__pycache__", ".venv", "venv", ".gradle", "build", "node_modules",
    "/XF", ".env", ".multi_stream_secret", ".mt5_bridge_secret", ".multi_stream_channels.json", ".multi_stream_settings.json",
    ".youtube_channels.json", ".youtube_live_discovery.json", "*.sqlite", "*.sqlite3", "*.db", "*.log", "*.bak", "*.pyc", "*.pyo", "*.jks", "*.keystore"
)
& robocopy @backupArgs "/LOG:$backupLog" | Out-Null
$backupCode = $LASTEXITCODE
if ($backupCode -ge 8) { throw "Could not create the source rollback snapshot (robocopy $backupCode). No files were updated." }
$script:UpdateBackupReady = $true
Write-Update "Created source rollback snapshot at $script:UpdateBackup (credentials, database, venv and models excluded)."
# Pause the watchdog to prevent it from racing the source overlay. Keep llama.cpp running to avoid reloading the 1.1 GB Qwen vision model during this source-only update.
try { Stop-ScheduledTask -TaskName $TaskName -ErrorAction Stop; Write-Update "Paused the QUANT PILOT watchdog." } catch { Write-Update "Watchdog task was not active; continuing with identified process shutdown." }

$Root = (Resolve-Path -LiteralPath $Repo).Path
foreach ($processInfo in (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
    $cmd = [string]$processInfo.CommandLine
    $isBackend = ($cmd -match "uvicorn.*main:app") -and ($cmd -match [regex]::Escape($Root))
    $isWorker = ($cmd -match "stream_ingest[.]py") -and ($cmd -match [regex]::Escape($Root))
    if ($isBackend -or $isWorker) {
        try {
            & taskkill.exe /PID ([int]$processInfo.ProcessId) /T /F | Out-Null
            Write-Update "Stopped existing QUANT PILOT process PID $($processInfo.ProcessId)."
        } catch { Write-Update "Could not stop PID $($processInfo.ProcessId): $($_.Exception.Message)" }
    }
}
Start-Sleep -Milliseconds 700

# Overlay only source files; explicitly retain user config, broker credentials,
# local model binaries, venv, SQLite journal and per-channel runtime state.
$copyLog = Join-Path $Logs "fast-multistream-robocopy.txt"
$copyArgs = @(
    $Package, $Repo, "/E", "/COPY:DAT", "/DCOPY:DAT", "/R:1", "/W:1", "/NFL", "/NDL", "/NP",
    "/XD", ".git", "__pycache__", ".venv", "venv", ".gradle", "build", "node_modules",
    "/XF", ".env", ".multi_stream_secret", ".mt5_bridge_secret", ".multi_stream_channels.json", ".multi_stream_settings.json",
    ".youtube_channels.json", ".youtube_live_discovery.json", "*.sqlite", "*.sqlite3", "*.db", "*.log", "*.bak", "*.pyc", "*.pyo", "*.jks", "*.keystore"
)
& robocopy @copyArgs "/LOG:$copyLog"
$copyCode = $LASTEXITCODE
if ($copyCode -ge 8) { throw "Source update copy failed (robocopy exit $copyCode). See $copyLog" }
Write-Update "Updated source files without replacing .env, channels, settings, broker secrets, database or model cache."

# Enforce the known hardware profile while leaving all API keys/tokens untouched.
$envText = [IO.File]::ReadAllText($EnvFile)
$required = @{
    "QP_PHYSICAL_CPU_CORES"="2";
    "QP_MAX_ACTIVE_STREAMS"="10";
    "QP_MULTI_STREAM_FPS"="0.25";
    "QP_MULTI_REVIEW_SECONDS"="12";
    "QP_MULTI_MAX_SIDE"="854";
    "QP_LOCAL_QUEUE_WAIT_SECONDS"="20"
}
foreach ($key in $required.Keys) {
    if ($envText -match "(?m)^$key=") {
        $envText = [regex]::Replace($envText, "(?m)^$key=.*$", "$key=$($required[$key])")
    } else {
        $envText += "`r`n$key=$($required[$key])"
    }
}
[IO.File]::WriteAllText($EnvFile, $envText, (New-Object System.Text.UTF8Encoding($false)))

# Run fast, deterministic checks using the existing venv. Capture native streams
# through Start-Process to avoid PowerShell 5.1 NativeCommandError false positives.
$testOut = Join-Path $Logs "fast-multistream-tests.stdout.txt"
$testErr = Join-Path $Logs "fast-multistream-tests.stderr.txt"
$testLog = Join-Path $Logs "fast-multistream-tests.txt"
$testProcess = Start-Process -FilePath $VenvPython -ArgumentList "-m unittest discover -s tests -v" `
    -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow `
    -RedirectStandardOutput $testOut -RedirectStandardError $testErr -ErrorAction Stop
$testExit = [int]$testProcess.ExitCode
$testStdoutText = ""
$testStderrText = ""
if (Test-Path -LiteralPath $testOut) { $testStdoutText = [IO.File]::ReadAllText($testOut) }
if (Test-Path -LiteralPath $testErr) { $testStderrText = [IO.File]::ReadAllText($testErr) }
$allTestText = "Exit code: $testExit`r`n===== STDOUT =====`r`n" + $testStdoutText +
    "`r`n===== STDERR =====`r`n" + $testStderrText
[IO.File]::WriteAllText($testLog, $allTestText, (New-Object System.Text.UTF8Encoding($false)))
if ($testExit -ne 0) {
    Write-Update "Unit tests failed (exit $testExit). Full diagnostic log: $testLog"
    throw "Fast update validation failed; the backend was not restarted. See $testLog"
}
Write-Update "All project unit tests passed."

# Re-register/start the existing watchdog. It reuses the still-running Qwen server,
# starts the updated backend, and retains 24/7 supervision for the signed-in user.
$register = Join-Path $Repo "scripts\register_autostart.ps1"
if (-not (Test-Path -LiteralPath $register -PathType Leaf)) { throw "Watchdog registration script missing from updated source." }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $register
if ($LASTEXITCODE -ne 0) { throw "Could not restart the QUANT PILOT watchdog. Run scripts\start_windows.ps1 manually." }

# Confirm that the new backend is responsive; do not terminate an unknown port owner.
$deadline = (Get-Date).AddSeconds(90)
$health = $null
while ((Get-Date) -lt $deadline) {
    try {
        $health = Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 3
        if ($health.ok -eq $true -and ([string]$health.version -like "6.0.0-auto-execution*") -and $health.manual_trade_approval_required -eq $false) { break }
    } catch {}
    Start-Sleep -Seconds 2
}
if (-not $health -or $health.ok -ne $true -or ([string]$health.version -notlike "6.0.0-auto-execution*") -or $health.manual_trade_approval_required -ne $false) {
    throw "Updated backend did not become healthy within 90 seconds. Check $Logs\watchdog.log and backend\logs."
}
try { Start-Process "http://127.0.0.1:8000" } catch { Write-Update "Backend healthy; open http://127.0.0.1:8000 manually." }
Write-Update "Fast update completed. Dashboard: http://127.0.0.1:8000. Qwen model service was kept warm."
Write-Host ""
Write-Host "Updated QUANT PILOT. Existing Qwen cache and user data were preserved."
Write-Host "Dashboard: http://127.0.0.1:8000"
Write-Host "Diagnostics: $UpdateLog"
Write-Host "Previous source backup: $script:UpdateBackup"
