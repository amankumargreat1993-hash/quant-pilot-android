# Windows start launcher fix

The generated `scripts/start_windows.ps1` previously contained the installer batch body appended to the PowerShell string because of an accidental adjacent raw-string literal. This release removes that concatenation. The installer batch remains the separately packaged `INSTALL_QUANT_PILOT.bat`; `START_WINDOWS` now contains only PowerShell, while `START_BATCH` contains only Windows batch commands.

Regression coverage verifies generated PowerShell launcher content contains no `@echo off`, `setlocal`, `%QP_EXIT%`, or installer invocation, and that the standalone batch launcher remains a batch file.
