# QUANT PILOT implementation status — current source snapshot

## Implemented in source
- Windows CPU-local vision (Qwen3-VL 2B Q4) and audio ASR (Faster-Whisper base int8), one active full-analysis feed on the target PC.
- YouTube preset/custom search every 15 minutes, per-video live-state check every 60 seconds, saved channels, current broadcast resolver and individual Start/Stop controls.
- Up to four time-ordered visual frames, channel-specific layout hints, exact literal field citations, broadcast identity checks and video-first/audio-independent command corroboration.
- Current spreadsheet/trade-log rows can support—but never override—the live chart. Advertisements/unrelated/unknown/stale/mismatched content force WAIT.
- Automatic DEMO and LIVE order routing without per-trade approval for Zerodha Kite, Angel One SmartAPI and IC Markets MT5.
- Durable NSE entry/exit order state, partial fills, stable tags, stop verification/recreation, residual protection, trailing/partial/full lifecycle and restart reconciliation.
- MT5 automatic entry/action queues, exact IC Markets server/account mode/symbol/ticket, EA-side trailing/partial/full exit and terminal journal receipts.
- Consolidated dashboard journal, per-feed controls, emergency halt, channel provenance and lifecycle events.
- Distinct synthesized DEMO and REAL sound alerts for confirmed entries, partial exits, full exits, protective-stop fills and emergency exits; idempotent alert journal prevents duplicate sounds on reconnect.
- Windows 10 14393 installer uses local CPU llama.cpp and preserves existing credentials/database/settings; Qwen integrity failure triggers fresh-download retry.
- Pre-migration SQLite backups use POSIX mode 0600 or a verified restrictive Windows NTFS DACL (current account, LocalSystem and local Administrators; inherited permissions removed).

## Validation performed in this build container
- Python backend compile and complete unit test suite: **233/233 passed** in this build container.
- JavaScript syntax checks: run during packaging.
- Installer source is inspected and package ZIP integrity checked.
- Windows ACL command sequence is covered by a mocked regression test; a live Windows ACL test was not possible in this build container.

## Not validated in this environment
- Actual Windows 10 build 14393 install/runtime, live NTFS ACL application on the target PC, model throughput and 24/7 soak.
- Real Zerodha/Angel One broker login, order acceptance, exchange fills, account-specific order types/static-IP registration.
- MetaEditor MQL5 compile and actual IC Markets DEMO/REAL terminal orders/fills/exits.
- Compiled Android APK (source and Actions workflow are included).
- YouTube ad-skip click (not supported by the documented player API; app classifies ad breaks and pauses analysis).

This is a source release with fixture/fake-adapter tests, not a broker-certified production deployment. Do not mistake a passing unit test or an order request for a broker-confirmed fill.

Sound note: browser autoplay policies require the dashboard to be open and one user interaction (for example, clicking Start on a stream) before sound playback. The Fill sounds toggle is ON by default.

- Windows PowerShell unittest execution now uses Start-Process with separate stdout/stderr redirection. Normal unittest progress on stderr cannot become NativeCommandError; the process ExitCode alone decides pass/fail. Full stdout/stderr are retained in the Windows log directory.

- Windows Git staged-whitespace normalization added; strict cached diff validation retained.


## Windows retry and channel-catalogue correction (2026-12-18)
- The shipped 34-channel catalogue test now isolates the immutable default catalogue from the user's restored runtime channel file. A separate regression test verifies that custom saved channels are still merged, while they no longer change the 13 NSE-only / 20 MT5-only / 1 shared baseline assertion.
- Installer retries reuse the existing `%USERPROFILE%\QUANT-PILOT-WINDOWS` Git checkout and Python `.venv` when its origin matches the project. `git reset --mixed` updates the base without deleting working-tree files or local runtime state.
- The installer checks installed package versions and skips pip installation when requirements already match; it no longer upgrades pip on every retry.
- Existing Qwen GGUF files are checked for minimum size and `GGUF` magic. When both cached model files pass, the Hugging Face API/download step is skipped.
- Faster-Whisper, dependency and Hugging Face checks use redirected child-process output so warnings do not become terminating PowerShell errors.
- The complete source suite passes 233 tests in the build container. Windows PowerShell execution and actual on-device model loading remain unverified here.

## Windows launcher parser fix — 2026-12-18

Removed an accidental adjacent-string concatenation that appended the `INSTALL_QUANT_PILOT.bat` body to `scripts/start_windows.ps1`. Added a regression test ensuring PowerShell and batch launchers remain separate.

Windows start launcher parser fix: `scripts/start_windows.ps1` is now a pure PowerShell script; the installer and start/stop batch launchers remain separate `.bat` files. Regression tests compare the packaged PowerShell script with its generator template.
### Windows repeat-start behavior

`START_QUANT_PILOT.bat` and `scripts/start_windows.ps1` are idempotent: when port 8000 already serves this QUANT PILOT build, they reuse it, verify/start the local Qwen service, and open the dashboard instead of attempting a second Uvicorn process. An unrelated listener is identified with PID/process details and is never terminated automatically.
