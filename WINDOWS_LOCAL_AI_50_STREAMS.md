# Windows local-AI profile — Windows 10 build 14393 / 8 GB RAM

**Target:** Windows 10 Home x64 build 14393, Core i3-7100 (2 cores / 4 threads), 8 GB RAM, no discrete GPU assumed.

- Up to **50 saved channel definitions**.
- **Up to 10 simultaneous capture feeds total (5 NSE + 5 MT5)** with shared AI model lanes. This is a capture ceiling, not 50 concurrent or ten real-time AI workers; new starts are downshifted under measured CPU/RAM pressure.
- Local visual model: Qwen3-VL 2B Instruct Q4_K_M with Q8_0 mmproj through llama.cpp CPU.
- Audio: Faster-Whisper `base`, CPU `int8`, one worker.
- Capture ceiling: 10 feeds total, split 5 NSE + 5 MT5, subject to measured CPU/RAM admission limits. Each worker samples 0.25 FPS from a verified 480p–720p video stream, decodes keyframes only for preview, and uses one FFmpeg thread. One shared Qwen vision lane and one shared Whisper lane time-slice inference; review slots widen with model latency and host pressure. This does not mean ten independent real-time AI analyses. Stale or incomplete evidence fails closed to WAIT.
- The 2B model + Whisper on a 2-core/8 GB machine is a constrained profile. Review speed depends on stream complexity and memory pressure; no fixed latency or 24/7 uptime is guaranteed without measuring your PC.

## Windows compatibility and installation

The installer avoids WinGet and Windows Update. It uses direct official downloads for Python, Git, llama.cpp CPU, FFmpeg and Deno, then installs backend dependencies, downloads the GGUF model through the resumable Hugging Face Hub downloader, caches Whisper, runs source tests, and creates the project startup/watchdog setup. `INSTALL_QUANT_PILOT.bat` is the entry point.

Extract the ZIP into a new folder. For this existing installation, use `UPDATE_QUANT_PILOT.bat`: it overlays source only, pauses/restarts the watchdog, keeps llama.cpp/Qwen warm, reuses the existing Python environment, runs the tests and preserves `.env`, databases, channel settings and secrets. Use `INSTALL_QUANT_PILOT.bat` only for first setup or a missing runtime. Never include private runtime files in Git or share them.

## 24/7 operations

The watchdog can restart the backend and model process after a crash while the Windows user is signed in. The PC must remain powered, awake and connected. Sleep/hibernate, Windows sign-out, reboot without auto-login, network loss, YouTube changes, broker session expiry, MT5 terminal closure or broker maintenance will interrupt execution. A home PC is not a power/network redundant trading host.

## Current-feed model

The four preset search expressions are `NIFTY BANKNIFTY OPTION BUYING LIVE`, `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`, `GOLD BTCUSD TRADING LIVE`, and `FOREX GOLD BTCUSD TRADING LIVE`, plus a user custom query. Discovery runs every 15 minutes; current video live state is checked every 60 seconds. For each query, the search checks up to 30 candidates and returns up to five verified public/live videos with at least 500 concurrent viewers, ranked by current viewers. Only when none qualify does it select the top five current-live results by popularity (concurrent viewers when known, then total views, then original search order); lifetime views do not satisfy the 500-viewer threshold. Up to 50 channels are saved; up to ten capture feeds can be active when the live resource profile allows it, with a maximum of five per market. The actual admission ceiling is adjusted from available RAM and CPU pressure; new starts are reduced to five, three, two or one as resources become constrained, and existing feeds are never force-killed. Each active card has its own Start and Stop control. Discovery fills available active slots, up to the adaptive ceiling.

## Dashboard

The dashboard displays livestream/channel identity, active state, video/audio freshness, visual layout classification, cited frame and observed value for Entry/SL/TP/direction, independent audio transcript and sync result, execution mode/broker, all trade orders/tickets, confirmed quantity/fills, SL/TP/trailing history, partial/full exits, recovery state and P&L. A stop control is shown for streams even when the worker is STARTING or has stale PID metadata.
### Windows repeat-start behavior

`START_QUANT_PILOT.bat` and `scripts/start_windows.ps1` are idempotent: when port 8000 already serves this QUANT PILOT build, they reuse it, verify/start the local Qwen service, and open the dashboard instead of attempting a second Uvicorn process. An unrelated listener is identified with PID/process details and is never terminated automatically.
