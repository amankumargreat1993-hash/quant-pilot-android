$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Watchdog = Join-Path $PSScriptRoot "watchdog_windows.ps1"
if (-not (Test-Path $Watchdog)) { throw "QUANT PILOT watchdog script is missing." }
$TaskName = "QUANT PILOT - 24x7 Local AI"
$PowerShell = Join-Path $PSHOME "powershell.exe"
$Arguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Watchdog`""
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $Arguments
$UserId = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$env:USERNAME" } else { $env:USERNAME }
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $UserId
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$Principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Description "Starts and supervises QUANT PILOT local Qwen/Whisper backend and its selected DEMO/LIVE routing mode." -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Write-Host "Registered and started QUANT PILOT logon watchdog. Keep the PC awake and the Windows user session signed in."
