# Windows local-AI profile — Windows 10 build 14393 / 8 GB RAM

**Target:** Windows 10 Home x64 build 14393, Core i3-7100 (2 cores / 4 threads), 8 GB RAM, no discrete GPU assumed.

- Up to **50 saved channel definitions**.
- **One active full-AI livestream total** across NSE options and MT5. This is an intentional low-resource ceiling, not 50 concurrent AI workers.
- Local visual model: Qwen3-VL 2B Instruct Q4_K_M with Q8_0 mmproj through llama.cpp CPU.
- Audio: Faster-Whisper `base`, CPU `int8`, one worker.
- Sampling defaults are low-latency/low-load: 0.25 FPS, frame max side 720, review every 30 seconds, one bounded visual inference lane and one bounded ASR lane. The app fails closed to WAIT when evidence is stale, overloaded or incomplete.
- The 2B model + Whisper on a 2-core/8 GB machine is a constrained profile. Review speed depends on stream complexity and memory pressure; no fixed latency or 24/7 uptime is guaranteed without measuring your PC.

## Windows compatibility and installation

The installer avoids WinGet and Windows Update. It uses direct official downloads for Python, Git, llama.cpp CPU, FFmpeg and Deno, then installs backend dependencies, downloads the GGUF model through the resumable Hugging Face Hub downloader, caches Whisper, runs source tests, and creates the project startup/watchdog setup. `INSTALL_QUANT_PILOT.bat` is the entry point.

Extract the ZIP into a new folder before installing. Existing project secrets, `.env`, database and user channel settings are preserved from the old project folder when the installer rotates it to a timestamped backup. Never include those private files in Git or share them.

## 24/7 operations

The watchdog can restart the backend and model process after a crash while the Windows user is signed in. The PC must remain powered, awake and connected. Sleep/hibernate, Windows sign-out, reboot without auto-login, network loss, YouTube changes, broker session expiry, MT5 terminal closure or broker maintenance will interrupt execution. A home PC is not a power/network redundant trading host.

## Current-feed model

The four preset search expressions are `NIFTY BANKNIFTY OPTION BUYING LIVE`, `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`, `GOLD BTCUSD TRADING LIVE`, and `FOREX GOLD BTCUSD TRADING LIVE`, plus a user custom query. Discovery runs every 15 minutes; current video live state is checked every 60 seconds. Up to 50 channels are saved; the current active limit is one. Each active card has its own Start and Stop control.

## Dashboard

The dashboard displays livestream/channel identity, active state, video/audio freshness, visual layout classification, cited frame and observed value for Entry/SL/TP/direction, independent audio transcript and sync result, execution mode/broker, all trade orders/tickets, confirmed quantity/fills, SL/TP/trailing history, partial/full exits, recovery state and P&L. A stop control is shown for streams even when the worker is STARTING or has stale PID metadata.
### Windows repeat-start behavior

`START_QUANT_PILOT.bat` and `scripts/start_windows.ps1` are idempotent: when port 8000 already serves this QUANT PILOT build, they reuse it, verify/start the local Qwen service, and open the dashboard instead of attempting a second Uvicorn process. An unrelated listener is identified with PID/process details and is never terminated automatically.
