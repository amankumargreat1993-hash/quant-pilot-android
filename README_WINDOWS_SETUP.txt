QUANT PILOT — WINDOWS 10 BUILD 14393 SETUP
=========================================

1. Extract the all-in-one ZIP into a NEW folder.
2. Double-click INSTALL_QUANT_PILOT.bat.
3. The installer installs Python dependencies, portable llama.cpp CPU runtime, Qwen3-VL 2B Q4 + mmproj, FFmpeg, Deno and Faster-Whisper base int8.
4. Double-click START_QUANT_PILOT.bat.
5. Open http://127.0.0.1:8000.
6. Use STOP_QUANT_PILOT.bat to stop the backend, stream workers and only QUANT PILOT's own model server.

The installer overlays this tested release onto a clean Git clone while preserving an existing backend/.env, channel settings, bridge secrets and SQLite trade database. It does not overwrite credentials or private state. It does not use WinGet or Windows Update. Qwen integrity failures trigger an automatic fresh-download retry; do not manually delete the model folder.

AUTOMATIC OPERATION
-------------------
- One global DEMO/LIVE selector and broker selector; no per-trade manual approval queue.
- YouTube search presets and saved custom query repeat every 15 minutes. Prefer up to five public live streams with 500+ concurrent viewers; only when none qualify, use the top five live results by popularity. Active exact video is checked every 60 seconds.
- Every feed has an independent Start/Stop control; manual Stop suppresses that exact video from immediate re-follow.
- Video frames are reviewed first. The system adapts to charts, zones, annotations, trade cards, order tables and current spreadsheet rows. Entry/SL/TP values need literal evidence in recent frames.
- Presenter Hindi/English/Hinglish audio is independently transcribed and checked against that exact broadcast and the visual trade before entries or lifecycle actions are routed.
- Ads, stale frames, unrelated content or audio/video mismatch force WAIT; there is no supported YouTube API to click Skip Ad.
- Zerodha Kite and Angel One SmartAPI support NIFTY/BANKNIFTY long options through separate adapters. DEMO is an internal paper ledger; LIVE uses the selected authenticated broker.
- IC Markets MT5 requires the EA compiled in MetaEditor and attached to the exact symbol chart. It automatically routes entries and ticket-specific SL/trailing/partial/full lifecycle actions in matching DEMO or REAL terminal mode.
- Dashboard journal identifies the originating channel/session, broker, symbol/contract, mode, entry/SL/TP, order IDs/ticket, fill state, SL history, partial/full exits and P&L.

SAFETY AND RECOVERY
-------------------
The system confirms fills before recording an open position, verifies protective stops, reconciles partial fills, uses stable order tags to prevent duplicate submissions after timeouts, and persists pending exits for restart recovery. If an order outcome or protective stop cannot be confirmed, the trade enters CRITICAL_RECOVERY and new entries pause. Emergency stop, account/server identity, quote age, spread, price deviation, quantity/lot and risk validations remain active. These are automatic integrity controls, not trade-by-trade approval.

PERFORMANCE / 24x7
------------------
The i3-7100 / 8 GB PC has a capture ceiling of 10 feeds total (5 NSE + 5 MT5), subject to live CPU/RAM admission, with shared model inference and up to 50 saved channels. Local models: Qwen3-VL 2B Q4, Q8 projector, Faster-Whisper base int8, llama.cpp CPU-only, one shared model lane, 480p–720p decode and bounded queues. Ten simultaneous real-time AI analyses are not promised. The watchdog restarts project services only while Windows is awake, online and signed in; it cannot operate through sleep/power/network failure.

IC MARKETS MT5 EA SETUP
-----------------------
1. Open MT5 desktop → File → Open Data Folder → MQL5 → Experts.
2. Copy mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5 into Experts.
3. Open MetaEditor, compile with F7, and fix any MetaEditor/environment-specific messages before attaching.
4. Attach the EA to the exact IC Markets Market Watch symbol chart (including any suffix).
5. Set the backend URL and unique bridge token in EA inputs; add that URL to MT5 WebRequest allowlist.
6. The EA reports the exact IC Markets account mode/server. Dashboard mode must match that terminal. It will not route a signal to a different symbol/ticket.

VALIDATION LIMITS
-----------------
Python tests use fake brokers and fixture data. They do not verify broker account credentials, broker API acceptance, exchange fills or MT5 MetaEditor compilation. Actual Windows build 14393 installation and 24/7 stress test have not been run in this environment. Verify the resulting order in Zerodha/Angel One order book or MT5 Trade/Journal; do not treat a local request as proof of a fill.

INSTALLER DIAGNOSTICS
---------------------
If any Python suite fails, complete output is saved to:
%LOCALAPPDATA%\QUANT-PILOT\logs\windows-unit-tests.txt
Model download log:
%LOCALAPPDATA%\QUANT-PILOT\logs\qwen-download.txt

EXECUTION SOUND ALERTS
----------------------
The dashboard journal has a Fill sounds toggle (ON by default). DEMO fills use a bright two-note sound; REAL fills use a different lower three-note sound. Sounds trigger only after a simulated or broker/MT5-terminal-confirmed fill, including partial/full exits and protective-stop fills. Keep the dashboard open and click/tap once in it (such as Start on a stream) to unlock browser audio. Browser policy prevents reliable playback while the browser is closed or before user interaction.


FAST RETRY BEHAVIOR
-------------------
After an interrupted install, run INSTALL_QUANT_PILOT.bat again from the new release folder.
The installer now reuses the existing %USERPROFILE%\QUANT-PILOT-WINDOWS Git checkout and
Python virtual environment when they belong to this repository. It preserves the user's
.env, database, saved channel catalogue, bridge tokens and model cache. When the existing
Python dependencies already satisfy the project requirements, pip is skipped. If both Qwen
GGUF files are cached and pass size/header checks, the model downloader is skipped too.
The channel-catalogue unit test checks only shipped defaults; saved custom channels remain
preserved and are still merged into the dashboard catalogue.

Windows start launcher parser fix: `scripts/start_windows.ps1` is now a pure PowerShell script; the installer and start/stop batch launchers remain separate `.bat` files. Regression tests compare the packaged PowerShell script with its generator template.
