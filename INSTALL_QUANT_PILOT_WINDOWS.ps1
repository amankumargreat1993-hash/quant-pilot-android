# QUANT PILOT Windows setup. Does not use WinGet or Windows Update.
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Package = Split-Path -Parent $MyInvocation.MyCommand.Path
$Repo = Join-Path $env:USERPROFILE "QUANT-PILOT-WINDOWS"
$Tools = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\tools"
$Downloads = Join-Path $env:TEMP "QUANT-PILOT-downloads"
New-Item -ItemType Directory -Force -Path $Tools,$Downloads | Out-Null

function Add-UserPath([string]$PathToAdd) {
    if (-not (Test-Path $PathToAdd)) { return }
    $current = [Environment]::GetEnvironmentVariable("Path", "User")
    $parts = @($current -split ';' | Where-Object { $_ })
    if ($parts -notcontains $PathToAdd) {
        [Environment]::SetEnvironmentVariable("Path", (($parts + $PathToAdd) -join ';'), "User")
    }
    if (($env:Path -split ';') -notcontains $PathToAdd) { $env:Path += ";$PathToAdd" }
}

function Download([string]$Url,[string]$OutFile) {
    Write-Host "Downloading $([IO.Path]::GetFileName($OutFile)) ..."
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
}

# Hardware preflight: use llama.cpp CPU binaries (Windows x64 CPU support floor: Windows 8).
# This intentionally supports the user's Windows 10 1607 / build 14393 without Ollama.
$os = Get-CimInstance Win32_OperatingSystem
if (-not [Environment]::Is64BitOperatingSystem) { throw "QUANT PILOT local AI requires 64-bit Windows." }
if ([int]$os.BuildNumber -lt 9200) { throw "This legacy CPU package requires 64-bit Windows 8 or newer. Detected build $($os.BuildNumber)." }
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$ramGB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$logical = [int]$cpu.NumberOfLogicalProcessors
Write-Host "Detected OS: $($os.Caption) build $($os.BuildNumber)"
Write-Host "CPU: $($cpu.Name) · logical processors: $logical · RAM: $ramGB GB"
Write-Host "Hardware profile: i3-7100 / 8 GB; up to 10 capture feeds (5 NSE + 5 MT5), sharing one Qwen + Whisper inference lane with staggered reviews and adaptive admission."
if ($ramGB -lt 7.0) { throw "At least 8 GB RAM is required for this low-resource local AI profile. Detected $ramGB GB." }

# 1) Python 3.12/3.11 discovery. Prefer a real python.exe before consulting py.exe.
# On this PC Python 3.12 is installed under LOCALAPPDATA, but the py launcher can
# report "No suitable Python runtime found" even when that executable is present.
# Probe child processes with redirected stdout/stderr so PowerShell 5.1's
# $ErrorActionPreference=Stop cannot turn launcher stderr into a fatal exception.
function Test-PythonExecutable([string]$Executable, [string]$Arguments) {
    if (-not $Executable -or -not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $null }
    $probeOut = Join-Path $Downloads ("python-probe-" + [guid]::NewGuid().ToString("N") + ".out")
    $probeErr = Join-Path $Downloads ("python-probe-" + [guid]::NewGuid().ToString("N") + ".err")
    try {
        $proc = Start-Process -FilePath $Executable -ArgumentList $Arguments -PassThru -Wait -NoNewWindow `
            -RedirectStandardOutput $probeOut -RedirectStandardError $probeErr -ErrorAction Stop
        if ($proc.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $probeOut)) { return $null }
        $lines = @(Get-Content -LiteralPath $probeOut -ErrorAction SilentlyContinue)
        if ($lines.Count -lt 2) { return $null }
        $resolvedExe = ([string]$lines[0]).Trim()
        $version = ([string]$lines[1]).Trim()
        if ($version -notin @("3.11", "3.12")) { return $null }
        if (-not (Test-Path -LiteralPath $resolvedExe -PathType Leaf)) { return $null }
        return $resolvedExe
    } catch {
        return $null
    } finally {
        Remove-Item -LiteralPath $probeOut,$probeErr -Force -ErrorAction SilentlyContinue
    }
}

$Python = $null
$pythonProbeArgs = '-c "import sys; print(sys.executable); print(str(sys.version_info[0]) + chr(46) + str(sys.version_info[1]))"'
$pythonCandidates = @()
if ($env:LOCALAPPDATA) {
    $pythonCandidates += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe")
    $pythonCandidates += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe")
    $pythonRoot = Join-Path $env:LOCALAPPDATA "Programs\Python"
    if (Test-Path -LiteralPath $pythonRoot) {
        $pythonCandidates += Get-ChildItem -LiteralPath $pythonRoot -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match '^Python3(11|12)$' } |
            ForEach-Object { Join-Path $_.FullName "python.exe" }
    }
}
$pythonCandidates += @(
    (Join-Path $env:ProgramFiles "Python312\python.exe"),
    (Join-Path $env:ProgramFiles "Python311\python.exe"),
    "C:\Python312\python.exe",
    "C:\Python311\python.exe"
)
$pythonCandidates += Get-Command python.exe -All -ErrorAction SilentlyContinue |
    Where-Object { $_.Source -and $_.Source -notmatch '\\WindowsApps\\' } |
    ForEach-Object { $_.Source }

# Deduplicate paths, then probe actual executables. This detects the user's
# C:\Users\...\AppData\Local\Programs\Python\Python312\python.exe directly.
foreach ($candidate in ($pythonCandidates | Where-Object { $_ } | Select-Object -Unique)) {
    $Python = Test-PythonExecutable ([string]$candidate) $pythonProbeArgs
    if ($Python) { break }
}

# Use the launcher only as a secondary lookup, and run it as a child process
# with stderr redirected. A missing launcher runtime is harmless and triggers install.
if (-not $Python) {
    $PyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($PyLauncher -and $PyLauncher.Source) {
        $Python = Test-PythonExecutable $PyLauncher.Source ('-3.12 ' + $pythonProbeArgs)
        if (-not $Python) { $Python = Test-PythonExecutable $PyLauncher.Source ('-3.11 ' + $pythonProbeArgs) }
    }
}

if (-not $Python) {
    Write-Host "No usable Python 3.11/3.12 executable found. Installing official Python 3.12.10 for the current Windows user..."
    $PythonInstaller = Join-Path $Downloads "python-3.12.10-amd64.exe"
    if (-not (Test-Path -LiteralPath $PythonInstaller)) {
        Download "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" $PythonInstaller
    }
    $pythonInstall = Start-Process -FilePath $PythonInstaller `
        -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0" `
        -PassThru -Wait
    $expectedPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    Add-UserPath (Split-Path $expectedPython -Parent)
    Add-UserPath (Join-Path (Split-Path $expectedPython -Parent) "Scripts")
    if ($pythonInstall.ExitCode -notin @(0,3010) -and -not (Test-Path -LiteralPath $expectedPython)) {
        throw "Python installer failed with exit code $($pythonInstall.ExitCode)."
    }
    $Python = Test-PythonExecutable $expectedPython $pythonProbeArgs
}
if (-not $Python) { throw "Python 3.11/3.12 could not be located or started. The installer checked the standard per-user Python folders and safely installed Python 3.12.10 if needed." }
Write-Host "Python: $Python"
# Full source tests are run after this exact package snapshot is overlaid and
# the backend venv dependencies are installed. Do not run the patched repo's
# tests against an unrelated system Python before dependency setup.

# Microsoft Visual C++ runtime is a direct Microsoft installer (needed by native speech wheels).
if (-not (Test-Path (Join-Path $env:WINDIR "System32\vcruntime140_1.dll"))) {
    $vcInstaller = Join-Path $Downloads "vc_redist.x64.exe"
    Download "https://aka.ms/vs/17/release/vc_redist.x64.exe" $vcInstaller
    $vcProcess = Start-Process -FilePath $vcInstaller -ArgumentList "/install /quiet /norestart" -PassThru -Wait
    if ($vcProcess.ExitCode -notin @(0,3010) -and -not (Test-Path (Join-Path $env:WINDIR "System32\vcruntime140_1.dll"))) {
        throw "Microsoft Visual C++ runtime installation failed (exit $($vcProcess.ExitCode))."
    }
}

# 2) Git for Windows: direct GitHub release download, no package manager.
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/git-for-windows/git/releases/latest" -Headers @{"User-Agent"="QUANT-PILOT-setup"}
    $asset = $release.assets | Where-Object { $_.name -match '^Git-.*-64-bit\.exe$' } | Select-Object -First 1
    if (-not $asset) { throw "Could not locate the current Git for Windows installer in the official release." }
    $gitInstaller = Join-Path $Downloads $asset.name
    Download $asset.browser_download_url $gitInstaller
    Start-Process -FilePath $gitInstaller -ArgumentList "/VERYSILENT /NORESTART /SP- /SUPPRESSMSGBOXES /CURRENTUSER" -Wait
    Add-UserPath (Join-Path $env:ProgramFiles "Git\cmd")
    Add-UserPath (Join-Path $env:LOCALAPPDATA "Programs\Git\cmd")
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "Git is not available. Reopen PowerShell after the Git installer, then rerun this script." }

# 3) llama.cpp portable CPU runtime. Official llama-install requirements list Windows 8 for x64 CPU.
$llamaDir = Join-Path $Tools "llama.cpp"
$llamaExe = Join-Path $llamaDir "llama-server.exe"
if (-not (Test-Path $llamaExe)) {
    # IMPORTANT: GitHub's /releases/latest endpoint excludes prereleases. llama.cpp
    # publishes its Windows CPU binaries on bNNNNN prereleases, so the Python resolver
    # scans the full official release list and selects the newest valid x64 CPU archive.
    $Resolver = Join-Path $Package "resolve_llama_asset.py"
    if (-not (Test-Path $Resolver)) { throw "The package is incomplete: resolve_llama_asset.py is missing." }
    $assetJson = & $Python $Resolver
    if ($LASTEXITCODE -ne 0 -or -not $assetJson) { throw "Could not resolve an official llama.cpp Windows x64 CPU release. No files were installed from an unverified source." }
    try { $asset = ($assetJson | ConvertFrom-Json) } catch { throw "The llama.cpp release resolver returned invalid metadata." }
    if (-not $asset.url -or $asset.url -notmatch '^https://github\.com/ggml-org/llama\.cpp/releases/download/b\d+/llama-b\d+-bin-win-cpu-x64\.zip$') {
        throw "The llama.cpp resolver returned a URL that does not match the official Windows x64 CPU release pattern."
    }
    Write-Host "Selected official llama.cpp release $($asset.tag): $($asset.name)"
    $llamaZip = Join-Path $Downloads $asset.name
    Download $asset.url $llamaZip
    $llamaExtract = Join-Path $Downloads "llama-cpp-extract"
    if (Test-Path $llamaExtract) { Remove-Item $llamaExtract -Recurse -Force }
    Expand-Archive -Path $llamaZip -DestinationPath $llamaExtract -Force
    $server = Get-ChildItem -Path $llamaExtract -Filter llama-server.exe -Recurse | Select-Object -First 1
    if (-not $server) { throw "Official llama.cpp archive did not contain llama-server.exe." }
    New-Item -ItemType Directory -Force -Path $llamaDir | Out-Null
    Get-ChildItem -Path $server.Directory.FullName -File | Copy-Item -Destination $llamaDir -Force
}
if (-not (Test-Path $llamaExe)) { throw "llama-server.exe is missing after extracting the official CPU runtime." }

# 4) FFmpeg portable ZIP.
$ffmpegExe = Join-Path $Tools "ffmpeg\bin\ffmpeg.exe"
if (-not (Test-Path $ffmpegExe)) {
    $zip = Join-Path $Downloads "ffmpeg-release-essentials.zip"
    Download "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" $zip
    $extract = Join-Path $Downloads "ffmpeg-extract"
    if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    $found = Get-ChildItem -Path $extract -Filter ffmpeg.exe -Recurse | Select-Object -First 1
    if (-not $found) { throw "FFmpeg archive did not contain ffmpeg.exe." }
    $ffmpegBin = Split-Path $found.FullName -Parent
    $targetBin = Join-Path $Tools "ffmpeg\bin"
    New-Item -ItemType Directory -Force -Path $targetBin | Out-Null
    # FFmpeg's shared build includes DLLs beside the executables; copy the
    # complete bin directory, not only ffmpeg.exe/ffprobe.exe.
    Get-ChildItem -Path $ffmpegBin -File | Copy-Item -Destination $targetBin -Force
}
Add-UserPath (Split-Path $ffmpegExe -Parent)

# 5) Deno JavaScript runtime for yt-dlp's current YouTube challenge support.
$denoExe = Join-Path $Tools "deno\deno.exe"
if (-not (Test-Path $denoExe)) {
    $zip = Join-Path $Downloads "deno-windows.zip"
    Download "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip" $zip
    $denoDir = Join-Path $Tools "deno"
    New-Item -ItemType Directory -Force -Path $denoDir | Out-Null
    Expand-Archive -Path $zip -DestinationPath $denoDir -Force
}
Add-UserPath (Split-Path $denoExe -Parent)

# 6) Reuse an existing project checkout on installer retries. The old installer
# moved the whole project aside and recloned it every time, throwing away the
# already-installed venv and forcing multi-minute pip/model work to repeat.
# Runtime data and .venv are ignored by Git and are deliberately retained.
$RepoBackup = $null
$RepoReady = $false
$PreserveRelativePaths = @(
    "backend\.env",
    "backend\quant_pilot_demo.sqlite3",
    "backend\quant_pilot_demo.sqlite3-wal",
    "backend\quant_pilot_demo.sqlite3-shm",
    "backend\.youtube_live_discovery.json",
    "backend\.youtube_channels.json",
    "backend\.multi_stream_channels.json",
    "backend\.multi_stream_settings.json",
    "backend\.multi_stream_secret",
    "backend\.mt5_bridge_secret"
)
if (Test-Path -LiteralPath $Repo) {
    $oldStop = Join-Path $Repo "scripts\stop_windows.ps1"
    if (Test-Path -LiteralPath $oldStop) {
        try { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $oldStop } catch { Write-Warning "Could not stop the previous QP service cleanly: $($_.Exception.Message)" }
    }
    $gitDir = Join-Path $Repo ".git"
    if (Test-Path -LiteralPath $gitDir) {
        $gitConfigPath = Join-Path $gitDir "config"
        $gitConfigText = if (Test-Path -LiteralPath $gitConfigPath) { [IO.File]::ReadAllText($gitConfigPath) } else { "" }
        if ($gitConfigText -match '(?ms)\[remote "origin"\].*?url\s*=\s*https://github\.com/amankumargreat1993-hash/quant-pilot-android(?:\.git)?\s*(?:\r?\n|$)') {
            Write-Host "Reusing existing Git checkout and Python environment; updating only the source base..."
            & git -C $Repo fetch --depth=1 origin main
            if ($LASTEXITCODE -ne 0) { throw "Could not refresh the existing Git checkout. Check internet access and rerun; the previous project folder is preserved." }
            # --mixed updates HEAD/index while preserving every working-tree
            # file, including user edits and untracked local config. The tested
            # release overlay below then refreshes its owned source files.
            & git -C $Repo reset --mixed FETCH_HEAD
            if ($LASTEXITCODE -ne 0) { throw "Could not update the existing checkout to origin/main." }
            $RepoReady = $true
        }
    }
    if (-not $RepoReady) {
        $RepoBackup = $Repo + ".backup-" + (Get-Date -Format "yyyyMMdd-HHmmss")
        Move-Item -LiteralPath $Repo -Destination $RepoBackup
        Write-Host "Preserved previous QUANT PILOT folder at $RepoBackup"
    }
}
if (-not $RepoReady) {
    git clone https://github.com/amankumargreat1993-hash/quant-pilot-android.git $Repo
    if ($LASTEXITCODE -ne 0) { throw "Git clone failed." }
    if ($RepoBackup) {
        foreach ($relative in $PreserveRelativePaths) {
            $saved = Join-Path $RepoBackup $relative
            if (Test-Path -LiteralPath $saved -PathType Leaf) {
                $target = Join-Path $Repo $relative
                $parent = Split-Path -Parent $target
                New-Item -ItemType Directory -Force -Path $parent | Out-Null
                Copy-Item -LiteralPath $saved -Destination $target -Force
                Write-Host "Restored runtime data: $relative"
            }
        }
    }
}
$copyLog = Join-Path $Downloads "quant-pilot-source-overlay.txt"
$copyArgs = @(
    $Package, $Repo, "/E", "/COPY:DAT", "/DCOPY:DAT", "/R:2", "/W:2", "/NFL", "/NDL", "/NP",
    "/XD", ".git", "__pycache__", ".venv", "venv", ".gradle", "build", "node_modules",
    "/XF", ".env", ".multi_stream_secret", ".mt5_bridge_secret", ".multi_stream_channels.json", ".multi_stream_settings.json",
    ".youtube_channels.json", ".youtube_live_discovery.json", "*.sqlite", "*.sqlite3", "*.db", "*.log", "*.bak", "*.pyc", "*.pyo", "*.jks", "*.keystore"
)
& robocopy @copyArgs "/LOG:$copyLog"
$copyCode = $LASTEXITCODE
if ($copyCode -ge 8) { throw "Release source overlay failed (robocopy exit $copyCode). See $copyLog" }

# Backend virtual environment and local inference dependencies.
$VenvPython = Join-Path $Repo "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) { & $Python -m venv (Join-Path $Repo "backend\.venv") }
# On a retry, retain the existing venv and skip the network resolver when the
# exact project dependencies are already importable. Do not upgrade pip on every
# run; it adds startup time and can introduce unrelated version changes.
$dependencyProbe = @'
import importlib.metadata as metadata
import re

def numeric_version(name):
    pieces = [int(x) for x in re.findall(r"\d+", metadata.version(name))[:3]]
    return tuple((pieces + [0, 0, 0])[:3])

checks = {
 "fastapi": ((0, 115, 0), (1, 0, 0)), "uvicorn": ((0, 30, 0), (1, 0, 0)),
 "kiteconnect": ((5, 0, 0), (6, 0, 0)), "python-dotenv": ((1, 0, 0), (2, 0, 0)),
 "httpx": ((0, 27, 0), (1, 0, 0)), "websockets": ((14, 0, 0), (17, 0, 0)),
 "yt-dlp": (None, None), "faster-whisper": ((1, 2, 1), (2, 0, 0)), "psutil": ((5, 9, 0), (8, 0, 0))
}
for name, (minimum, maximum) in checks.items():
    value = numeric_version(name)
    if minimum is not None and value < minimum: raise SystemExit(2)
    if maximum is not None and value >= maximum: raise SystemExit(2)
print("DEPENDENCIES_OK")
'@
$dependencyOut = Join-Path $Downloads "qp-dependency-check.py"
$dependencyStdout = Join-Path $Downloads "qp-dependency-check.stdout.txt"
$dependencyStderr = Join-Path $Downloads "qp-dependency-check.stderr.txt"
[IO.File]::WriteAllText($dependencyOut, $dependencyProbe, (New-Object System.Text.UTF8Encoding($false)))
$dependencyProcess = Start-Process -FilePath $VenvPython -ArgumentList ('"{0}"' -f $dependencyOut) `
    -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow `
    -RedirectStandardOutput $dependencyStdout -RedirectStandardError $dependencyStderr
$dependencyExitCode = [int]$dependencyProcess.ExitCode
if ($dependencyExitCode -ne 0) {
    Write-Host "Installing missing/outdated backend dependencies..."
    $requirementsOut = Join-Path $Downloads "qp-requirements.stdout.txt"
    $requirementsErr = Join-Path $Downloads "qp-requirements.stderr.txt"
    $requirementsArgs = '-m pip install --disable-pip-version-check -r "{0}"' -f (Join-Path $Repo "backend\requirements.txt")
    $requirementsProcess = Start-Process -FilePath $VenvPython -ArgumentList $requirementsArgs `
        -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow `
        -RedirectStandardOutput $requirementsOut -RedirectStandardError $requirementsErr
    if (Test-Path $requirementsOut) { Write-Host ([IO.File]::ReadAllText($requirementsOut).TrimEnd()) }
    if (Test-Path $requirementsErr) { $pipDiagnostic = [IO.File]::ReadAllText($requirementsErr); if ($pipDiagnostic.Trim()) { Write-Host $pipDiagnostic.TrimEnd() } }
    if ([int]$requirementsProcess.ExitCode -ne 0) { throw "Backend dependency installation failed. See $requirementsErr" }
} else {
    Write-Host "Backend dependencies already match; skipping pip installation."
}
# Hugging Face Hub downloader supports Xet/LFS redirects and resumable downloads.
# Install the optional accelerator only when it is absent; never upgrade it every retry.
$hfProbe = Join-Path $Downloads "qp-hf-check.py"
$hfStdout = Join-Path $Downloads "qp-hf-check.stdout.txt"
$hfStderr = Join-Path $Downloads "qp-hf-check.stderr.txt"
[IO.File]::WriteAllText($hfProbe, "import huggingface_hub, hf_xet`nprint('HF_OK')`n", (New-Object System.Text.UTF8Encoding($false)))
$hfProcess = Start-Process -FilePath $VenvPython -ArgumentList ('"{0}"' -f $hfProbe) `
    -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow `
    -RedirectStandardOutput $hfStdout -RedirectStandardError $hfStderr
if ([int]$hfProcess.ExitCode -ne 0) {
    $hfInstallOut = Join-Path $Downloads "qp-hf-install.stdout.txt"
    $hfInstallErr = Join-Path $Downloads "qp-hf-install.stderr.txt"
    $hfInstallProcess = Start-Process -FilePath $VenvPython -ArgumentList '-m pip install --disable-pip-version-check "huggingface_hub[hf_xet]"' `
        -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow -RedirectStandardOutput $hfInstallOut -RedirectStandardError $hfInstallErr
    if ([int]$hfInstallProcess.ExitCode -ne 0) {
        Write-Warning "Optional hf_xet acceleration was unavailable; installing the standard resumable Hub downloader."
        $hfFallbackProcess = Start-Process -FilePath $VenvPython -ArgumentList '-m pip install --disable-pip-version-check "huggingface_hub>=0.30"' `
            -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow -RedirectStandardOutput $hfInstallOut -RedirectStandardError $hfInstallErr
        if ([int]$hfFallbackProcess.ExitCode -ne 0) { throw "Could not install the Hugging Face resumable model downloader. See $hfInstallErr" }
    }
} else {
    Write-Host "Hugging Face downloader and Xet accelerator already installed."
}

# Install a local-only .env without overwriting any pre-existing credentials.
$EnvFile = Join-Path $Repo "backend\.env"
if (-not (Test-Path $EnvFile)) { Copy-Item (Join-Path $Repo "backend\.env.example") $EnvFile }
$envText = Get-Content $EnvFile -Raw
$requiredEnv = @{
    "QP_AI_PROVIDER"="LOCAL"; "QP_OLLAMA_URL"="http://127.0.0.1:8080"; "QP_LLAMACPP_URL"="http://127.0.0.1:8080";
    "QP_VISION_MODEL"="qwen3-vl-2b"; "QP_WHISPER_MODEL"="base";
    "QP_WHISPER_DEVICE"="cpu"; "QP_WHISPER_COMPUTE_TYPE"="int8"; "QP_WHISPER_CPU_THREADS"="1";
    "QP_PHYSICAL_CPU_CORES"="2"; "QP_MAX_ACTIVE_STREAMS"="10"; "QP_MULTI_STREAM_FPS"="0.25"; "QP_LOCAL_AUDIO_WINDOW_SECONDS"="8"; "QP_MULTI_REVIEW_SECONDS"="12"; "QP_MULTI_MAX_SIDE"="854";
    "QP_LOCAL_QUEUE_WAIT_SECONDS"="20"; "QP_LOCAL_MAX_TRANSCRIPT_AGE_SECONDS"="30"; "QP_LOCAL_VISION_TIMEOUT_SECONDS"="150"
}
foreach ($key in $requiredEnv.Keys) {
    if ($envText -match "(?m)^$key=") { $envText = [regex]::Replace($envText, "(?m)^$key=.*$", "$key=$($requiredEnv[$key])") }
    else { $envText += "`r`n$key=$($requiredEnv[$key])" }
}
# Write UTF-8 without a BOM so python-dotenv reads the first key reliably.
[System.IO.File]::WriteAllText($EnvFile, $envText, (New-Object System.Text.UTF8Encoding($false)))

# Download Qwen3-VL through huggingface_hub. Its internal cache is intentionally
# preserved after failure, so rerunning setup resumes a partial 1.5 GB transfer.
$modelDir = Join-Path $Tools "models\qwen3-vl-2b"
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
$modelFile = Join-Path $modelDir "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
$mmprojFile = Join-Path $modelDir "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"
$ModelDownloader = Join-Path $Package "download_qwen_models.py"
if (-not (Test-Path $ModelDownloader)) { throw "Package is incomplete: download_qwen_models.py is missing." }
$ModelLogDir = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\logs"
New-Item -ItemType Directory -Force -Path $ModelLogDir | Out-Null
$ModelLog = Join-Path $ModelLogDir "qwen-download.txt"
$ModelStdout = Join-Path $ModelLogDir "qwen-download.stdout.txt"
$ModelStderr = Join-Path $ModelLogDir "qwen-download.stderr.txt"
Remove-Item -LiteralPath $ModelStdout,$ModelStderr -Force -ErrorAction SilentlyContinue

function Test-GgufCache([string]$Path, [long]$MinimumBytes) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $file = $null
    try {
        $info = Get-Item -LiteralPath $Path
        if ([long]$info.Length -lt $MinimumBytes) { return $false }
        $file = [IO.File]::OpenRead($Path)
        $header = New-Object byte[] 4
        if ($file.Read($header, 0, 4) -ne 4) { return $false }
        return ([Text.Encoding]::ASCII.GetString($header) -eq "GGUF")
    } catch { return $false }
    finally { if ($file) { $file.Dispose() } }
}

# The two GGUF files are large. When both already exist and pass size/header
# checks, skip the Hub metadata request and downloader completely on retries.
$modelsCached = (Test-GgufCache $modelFile 800000000) -and (Test-GgufCache $mmprojFile 300000000)
if ($modelsCached) {
    Write-Host "Qwen3-VL model and mmproj cache verified locally; skipping model downloader."
} else {

# IMPORTANT for Windows PowerShell 5.1: do not pipe native stderr through
# `2>&1 | Tee-Object` while $ErrorActionPreference is Stop. A harmless Hugging
# Face unauthenticated-rate-limit warning is written to stderr and PowerShell
# 5.1 can promote it to NativeCommandError, aborting a successful download.
# Start-Process redirects the two native streams to files without interpreting
# stderr as a PowerShell error. The real process exit code is authoritative.
$modelArguments = '"{0}" --destination "{1}"' -f $ModelDownloader,$modelDir
$modelProcess = Start-Process -FilePath $VenvPython -ArgumentList $modelArguments `
    -WorkingDirectory $Package -PassThru -Wait -NoNewWindow `
    -RedirectStandardOutput $ModelStdout -RedirectStandardError $ModelStderr
$modelExitCode = [int]$modelProcess.ExitCode
$modelStdoutText = if (Test-Path -LiteralPath $ModelStdout) { [IO.File]::ReadAllText($ModelStdout) } else { "" }
$modelStderrText = if (Test-Path -LiteralPath $ModelStderr) { [IO.File]::ReadAllText($ModelStderr) } else { "" }
$modelLogText = @(
    "Exit code: $modelExitCode"
    "===== STDOUT ====="
    $modelStdoutText
    "===== STDERR (diagnostic; warnings are not failures) ====="
    $modelStderrText
) -join [Environment]::NewLine
[IO.File]::WriteAllText($ModelLog, $modelLogText, (New-Object System.Text.UTF8Encoding($false)))
if ($modelStdoutText.Trim()) { Write-Host $modelStdoutText.TrimEnd() }
if ($modelStderrText.Trim()) {
    Write-Host "Model downloader diagnostic output (also saved to $ModelLog):"
    Write-Host $modelStderrText.TrimEnd()
}
if ($modelExitCode -ne 0) {
    throw "Qwen3-VL downloader exited with code $modelExitCode. Full stdout/stderr diagnostic: $ModelLog. Partial cache is preserved for the next run."
}
if (-not (Test-GgufCache $modelFile 800000000) -or -not (Test-GgufCache $mmprojFile 300000000)) {
    throw "Qwen3-VL downloader exited but model files failed size/header validation. See $ModelLog."
}
}

# Start the local CPU-only vision server on loopback. The local model is shared by all feeds.
$llamaHealth = $false
try { Invoke-RestMethod "http://127.0.0.1:8080/v1/models" -TimeoutSec 3 | Out-Null; $llamaHealth = $true } catch {}
if (-not $llamaHealth) {
    $llamaArgs = @("-m", ('"' + $modelFile + '"'), "--mmproj", ('"' + $mmprojFile + '"'), "--host", "127.0.0.1", "--port", "8080", "--alias", "qwen3-vl-2b", "-t", "2", "-c", "4096", "-np", "1", "-ngl", "0", "--no-mmproj-offload")
    Start-Process -FilePath $llamaExe -ArgumentList $llamaArgs -WorkingDirectory $llamaDir -WindowStyle Hidden
    $deadline = (Get-Date).AddMinutes(5)
    do {
        Start-Sleep -Seconds 3
        try { Invoke-RestMethod "http://127.0.0.1:8080/v1/models" -TimeoutSec 3 | Out-Null; $llamaHealth = $true } catch {}
    } while (-not $llamaHealth -and (Get-Date) -lt $deadline)
}
if (-not $llamaHealth) { throw "llama.cpp did not become ready. Check Windows compatibility, model files and available RAM; no trades are permitted." }
$whisperProbe = Join-Path $Downloads "qp-whisper-cache-check.py"
$whisperStdout = Join-Path $Downloads "qp-whisper-cache-check.stdout.txt"
$whisperStderr = Join-Path $Downloads "qp-whisper-cache-check.stderr.txt"
[IO.File]::WriteAllText($whisperProbe, "from faster_whisper import WhisperModel`nWhisperModel('base', device='cpu', compute_type='int8', cpu_threads=1)`nprint('Faster-Whisper base cached.')`n", (New-Object System.Text.UTF8Encoding($false)))
$whisperProcess = Start-Process -FilePath $VenvPython -ArgumentList ('"{0}"' -f $whisperProbe) `
    -WorkingDirectory (Join-Path $Repo "backend") -PassThru -Wait -NoNewWindow `
    -RedirectStandardOutput $whisperStdout -RedirectStandardError $whisperStderr
if (Test-Path $whisperStdout) { Write-Host ([IO.File]::ReadAllText($whisperStdout).TrimEnd()) }
if ([int]$whisperProcess.ExitCode -ne 0) {
    if (Test-Path $whisperStderr) { Write-Host ([IO.File]::ReadAllText($whisperStderr).TrimEnd()) }
    throw "Faster-Whisper model cache check failed. See $whisperStderr"
}

# Validate before committing/pushing.
Push-Location $Repo
try {
    & $VenvPython -m compileall -q backend
    if ($LASTEXITCODE -ne 0) { throw "Python compile check failed." }
    $TestLogDir = Join-Path $env:LOCALAPPDATA "QUANT-PILOT\logs"
    New-Item -ItemType Directory -Force -Path $TestLogDir | Out-Null
    $UnitTestLog = Join-Path $TestLogDir "windows-unit-tests.txt"
    $UnitTestStdout = Join-Path $TestLogDir "windows-unit-tests.stdout.txt"
    $UnitTestStderr = Join-Path $TestLogDir "windows-unit-tests.stderr.txt"
    Remove-Item -LiteralPath $UnitTestStdout,$UnitTestStderr -Force -ErrorAction SilentlyContinue

    # Windows PowerShell 5.1 may convert native Python stderr into a terminating
    # NativeCommandError even when unittest is printing normal `... ok` progress.
    # Never invoke unittest through PowerShell's native pipeline. Capture both
    # process streams with Start-Process and trust only its actual exit code.
    $testProcess = Start-Process -FilePath $VenvPython `
        -ArgumentList "-m unittest discover -s tests -v" `
        -WorkingDirectory $Repo -PassThru -Wait -NoNewWindow `
        -RedirectStandardOutput $UnitTestStdout `
        -RedirectStandardError $UnitTestStderr -ErrorAction Stop
    $UnitTestExitCode = [int]$testProcess.ExitCode
    $UnitTestStdoutText = if (Test-Path -LiteralPath $UnitTestStdout) { [IO.File]::ReadAllText($UnitTestStdout) } else { "" }
    $UnitTestStderrText = if (Test-Path -LiteralPath $UnitTestStderr) { [IO.File]::ReadAllText($UnitTestStderr) } else { "" }
    $UnitTestLogText = @(
        "Exit code: $UnitTestExitCode"
        "===== STDOUT ====="
        $UnitTestStdoutText
        "===== STDERR (unittest verbose output normally appears here) ====="
        $UnitTestStderrText
    ) -join [Environment]::NewLine
    [IO.File]::WriteAllText($UnitTestLog, $UnitTestLogText, (New-Object System.Text.UTF8Encoding($false)))

    $UnitTestCombinedText = $UnitTestStdoutText + [Environment]::NewLine + $UnitTestStderrText
    $UnitTestLines = @($UnitTestCombinedText -split '\r?\n')
    if ($UnitTestExitCode -ne 0) {
        $FailedTests = @($UnitTestLines | Where-Object { $_ -match "^(FAIL:|ERROR:|FAILED \()" })
        if ($FailedTests.Count -gt 0) { Write-Host "Failing test summary:"; $FailedTests | ForEach-Object { Write-Host $_ } }
        Write-Host "Full test diagnostics: $UnitTestLog"
        throw "Unit tests failed (exit $UnitTestExitCode). Full diagnostic output: $UnitTestLog. Nothing was committed or pushed."
    }
    Write-Host "Unit tests passed (exit 0). Last test output:"
    $UnitTestLines | Where-Object { $_.Trim() } | Select-Object -Last 8 | ForEach-Object { Write-Host $_ }

    $AutoStartScript = Join-Path $Repo "scripts\register_autostart.ps1"
    if (Test-Path $AutoStartScript) {
        try {
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $AutoStartScript
            if ($LASTEXITCODE -ne 0) { Write-Warning "Automatic logon task could not be registered. START_QUANT_PILOT.bat remains available for manual startup." }
        } catch { Write-Warning "Task Scheduler setup was unavailable: $($_.Exception.Message)" }
    }

    # Normalize only modified/untracked UTF-8 text files before staging. This
    # preserves Markdown hard breaks as <br>, removes code trailing spaces,
    # and never opens .env, databases, model files or private runtime state.
    $WhitespaceNormalizer = Join-Path $Repo "scripts\normalize_git_whitespace.py"
    if (-not (Test-Path -LiteralPath $WhitespaceNormalizer)) { throw "Release package is missing scripts\normalize_git_whitespace.py." }
    & $VenvPython $WhitespaceNormalizer --root $Repo
    if ($LASTEXITCODE -ne 0) { throw "Changed-source whitespace normalization failed." }

    git config user.name "Aman Kumar"
    git config user.email "306958762+amankumargreat1993-hash@users.noreply.github.com"
    git add -A
    if ($LASTEXITCODE -ne 0) { throw "Git could not stage the project changes." }
    git diff --cached --check
    if ($LASTEXITCODE -ne 0) { throw "Staged diff whitespace/conflict-marker validation failed." }
    git diff --cached --quiet
    if ($LASTEXITCODE -eq 1) {
        git commit -m "Add low-resource Windows local AI, YouTube live discovery, Android monitor and final master prompt"
        if ($LASTEXITCODE -ne 0) { throw "Git commit failed; no push was attempted." }
    } elseif ($LASTEXITCODE -eq 0) {
        Write-Host "No new source changes to commit."
    } else {
        throw "Could not inspect staged Git changes."
    }
    git push origin main
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Local files and tests are ready, but GitHub push did not complete. Sign in using Git Credential Manager, then run: git -C `"$Repo`" push origin main"
    }
} finally { Pop-Location }

Write-Host ""
Write-Host "QUANT PILOT Windows setup finished. Project folder: $Repo"
Write-Host "Start backend: powershell -ExecutionPolicy Bypass -File `"$Repo\scripts\start_windows.ps1`""
Write-Host "Dashboard: http://127.0.0.1:8000"
Write-Host "Auto-start task: QUANT PILOT - 24x7 Local AI (runs only while signed in and PC is awake)."
Write-Host "Model status: http://127.0.0.1:8000/api/local-ai/status (llama.cpp on 127.0.0.1:8080)"
Write-Host "Android phone monitor: double-click START_QUANT_PILOT_PHONE.bat; Android remote-monitor APK is built by the GitHub Actions workflow after push."
Write-Host "Hardware profile: up to 10 capture feeds (5 NSE + 5 MT5), sharing Qwen3-VL 2B + Faster-Whisper base; staggered reviews and CPU/RAM admission downshift."
