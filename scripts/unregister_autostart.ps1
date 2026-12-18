$TaskName = "QUANT PILOT - 24x7 Local AI"
try { Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue } catch {}
try { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue; Write-Host "Removed QUANT PILOT automatic logon task." } catch {}
