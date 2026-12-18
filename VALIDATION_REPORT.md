# QUANT PILOT validation report

This report is generated with the current package. The complete Python suite, Python compilation, JavaScript syntax checks and ZIP integrity are run against the exact snapshot before release. See `PACKAGE_VALIDATION_REPORT.txt` for the measured counts and archive checksum.

Unit tests use fixture frames/audio and fake broker/terminal adapters. They cover automatic DEMO/LIVE mode selection, visual field citations, audio/video alignment, duplicate prevention, order-tag recovery, partial fills, protective-stop recovery, trailing and partial/full exits, MT5 ticket lifecycle and YouTube scheduler behavior.

The tests do not authenticate actual broker accounts, send real exchange orders, prove a fill, compile MQL5 in MetaEditor, install on Windows 10 build 14393, measure PC inference speed or prove 24/7 service stability. Those target-environment checks remain required before unattended deployment.

Ad breaks are detected and force WAIT; the YouTube player API has no supported skip-ad command. Android source/build workflow is provided, not a compiled APK.

The Windows installer runs the unittest suite via Start-Process with separate stdout/stderr redirection. This avoids PowerShell 5.1 promoting normal unittest progress written to stderr into NativeCommandError. The native process ExitCode is authoritative, and both streams are saved to the installer log folder.


Database migration backup privacy is platform-specific: POSIX uses chmod 0600; Windows removes inherited NTFS ACLs and grants the current account, LocalSystem and local Administrators. The installer stops schema migration if ACL creation or verification fails. Windows ACL commands are covered by a mocked regression test; actual NTFS behavior must still be exercised on Windows.

## Windows installer Git whitespace validation
- Changed-source normalizer converts Markdown hard-break spaces to `<br>`, trims code whitespace, and excludes private/runtime files.
- Python source LF is pinned via `.gitattributes`.

Windows start launcher parser fix: `scripts/start_windows.ps1` is now a pure PowerShell script; the installer and start/stop batch launchers remain separate `.bat` files. Regression tests compare the packaged PowerShell script with its generator template.
