# QUANT PILOT — Windows local-AI automatic livestream trading

**Project owner:** Aman Kumar<br>
**Repository:** https://github.com/amankumargreat1993-hash/quant-pilot-android<br>
**Target PC:** Windows 10 x64 build 14393, Intel i3-7100 (2C/4T), 8 GB RAM

QUANT PILOT discovers public YouTube trading livestreams and supports up to 10 simultaneous capture feeds total (5 NSE + 5 MT5), subject to a live CPU/RAM admission ceiling. All feeds share one Qwen vision lane and one Whisper audio lane; visual reviews are staggered and audio jobs are bounded so stale work is dropped rather than building an unbounded queue. This is not ten simultaneous real-time AI analysts. The engine analyses video frames first, independently transcribes presenter audio, reconciles the two sources and routes validated trades to the selected broker/mode. It has a consolidated trade journal and automatic trade lifecycle management.

## Automatic livestream discovery

The backend searches these exact presets plus the saved custom query every 15 minutes:

- `NIFTY BANKNIFTY OPTION BUYING LIVE`
- `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`
- `GOLD BTCUSD TRADING LIVE`
- `FOREX GOLD BTCUSD TRADING LIVE`

New public/live results appear in the dashboard. Per query, discovery prefers up to five streams with at least 500 **concurrent live viewers**, ranked by current audience. If no result reaches 500, it falls back to the top five current-live results by popularity (current viewers when known, then total views, then YouTube search rank); lifetime views never count as concurrent viewers. The scheduler checks each active video's exact live metadata every 60 seconds. A confirmed ended broadcast is stopped; temporary network or metadata errors are treated as UNKNOWN, not as proof that a stream ended. Every detected stream has its own Stop control. A manually stopped video is suppressed from immediate auto-restart.

## Video-first, audio-confirmed decisions

The local vision pass compares up to four recent frames in chronological order. It identifies presenter-specific layouts such as chart annotations, red/green risk zones, price labels, MT5 panels, order tables, trade cards and spreadsheets. It does not assume colour meaning, and saved per-channel profiles retain layout hints only—not old prices or signals.

A trade requires the current symbol, direction, entry, SL and TP to be visibly evidenced. The returned literal value for each field is checked against its cited frame; stale, missing or mismatched visual evidence means WAIT. A separate Hindi/English/Hinglish transcription is checked against the same YouTube broadcast ID and the current visual trade. Audio cannot silently fill missing chart prices. A visible spreadsheet/trade log is supporting evidence only when its active row, symbol, status/time and values agree with the newest live chart.

Advertisements, unrelated content, stale frames, reconnect mismatches and uncertain content force WAIT; no new entry or lifecycle action is authorised from them. YouTube does not expose a supported IFrame API command to click “Skip ad”, so the app pauses analysis during detected ad breaks rather than attempting an unsupported browser hack.

## Brokers and automatic execution

The dashboard has a global DEMO/LIVE mode and broker selection. Once a livestream is started, valid instructions are processed automatically; there is no per-trade approval queue.

- **Zerodha Kite:** NIFTY/BANKNIFTY long CE/PE options, current instrument/quote validation, real broker order IDs, fill reconciliation, protective stop, automatic trailing, whole-lot partial exit and full exit. DEMO uses the internal paper ledger; it does not submit an exchange order.
- **Angel One SmartAPI:** same isolated NSE options lifecycle through its own adapter and order book.
- **IC Markets MT5:** exact terminal symbol, account-mode/server checks and position-ticket-specific entry/lifecycle actions. Install and compile `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5` in MetaEditor, then attach it to each symbol chart the terminal must manage. The EA reports actual terminal order/position receipts to the dashboard.

Entries are not considered open until the broker/terminal confirms fills. NSE order handling tracks partial fills, cancels unfilled remainder before protecting the confirmed quantity, uses broker order tags to recover an ambiguous response, verifies active protective stops, reconciles stop fills, and persists exit intents so a restart does not blindly resubmit an exit. A rejected/cancelled stop is recreated before normal management continues. If broker state cannot be reconciled or protection cannot be confirmed, the position is visibly marked `CRITICAL_RECOVERY` and new entries are paused; the app does not invent a successful fill.

MT5 uses exact position tickets, terminal account mode, broker return codes, persistent terminal GlobalVariables and automatic reconciliation. It handles market entry, server-protected SL/TP, break-even/trailing, partial close and full close. No signal is routed to a different symbol or ticket.

The default lifecycle engine can partially exit at +1.5R, move SL to breakeven at +1R, ratchet protection at +2R, trail by 1R after +2.5R, and fully exit at the current target. Explicit, synchronised presenter instructions can tighten/modify SL/TP or request partial/full exits. The journal records channel, session, market, symbol/contract, mode, order IDs/tickets, fills, stop changes, partial/full exits, realised P&L and recovery events.

Risk caps, fresh-quote/spread/deviation checks, account/server identity checks, global emergency stop and critical-recovery handling remain active in LIVE mode. They are execution-integrity controls, not a per-trade manual approval step. Actual broker permissions, account setup, terminal availability and order acceptance remain broker-dependent.

## Performance profile

This PC has a configured capture ceiling of **10 simultaneous livestreams total (5 NSE + 5 MT5)**, subject to measured CPU/RAM admission, sharing one local AI inference pipeline. The app can save up to 50 channels, but ten simultaneous real-time vision/speech analyses are not claimed on an i3-7100 with 8 GB RAM. The Windows bundle uses CPU-only `llama.cpp`, Qwen3-VL 2B Q4, a Q8 vision projector, Faster-Whisper `base` int8, one shared model slot and bounded queues. Selected video must be verified at 480p or higher; sub-480p streams are rejected. Actual inference speed depends on available RAM, CPU thermals and model/runtime version.

## Update the existing Windows installation (recommended for the current PC)

1. Extract this ZIP into a new temporary folder.
2. Double-click **`UPDATE_QUANT_PILOT.bat`**. This is a source-only fast update: it reuses `%USERPROFILE%\QUANT-PILOT-WINDOWS` and its existing Python `.venv`, keeps the Qwen `llama.cpp` process warm, and does not redownload models or reinstall packages.
3. It preserves `backend/.env`, broker/API credentials, saved channels, local settings, bridge secrets, trade databases and logs. It creates a source-only rollback snapshot first; if validation or startup fails, it restores the prior source and watchdog. It then runs the project tests, updates the source and opens `http://127.0.0.1:8000`.
4. The dashboard should show the 10-feed hard ceiling (5 NSE + 5 MT5), subject to the live CPU/RAM admission limit. Under resource pressure, new-feed admission is reduced; already-running feeds are not force-killed. All feeds share one Qwen lane and one Whisper lane, so ten simultaneous real-time AI analyses are not promised.

## First-time installation only

For a PC without an existing QUANT PILOT environment, run `INSTALL_QUANT_PILOT.bat`. It installs Python 3.11/3.12, Git, CPU llama.cpp, FFmpeg, Deno and the local models. It does not use WinGet or Windows Update. Use `START_QUANT_PILOT.bat` and `STOP_QUANT_PILOT.bat` for later manual start/stop.

The installer keeps the complete test output in `%LOCALAPPDATA%\QUANT-PILOT\logs\windows-unit-tests.txt` if validation fails. Qwen downloads are resumable; if file integrity validation detects a corrupt/incomplete completed file, the next retry requests a fresh download automatically.

## 24/7 operation

The Windows logon watchdog supervises the backend and local model process. The PC must remain powered on, awake, connected to the internet and signed in. Windows sleep, power loss, logout, ISP failure, broker outage or YouTube access changes interrupt unattended service. Configure Windows power settings and a reliable network/UPS for continuous operation.

## Android monitor

`android_native_capture/` contains the Android remote-monitor source and GitHub Actions APK workflow. The phone is a dashboard remote; YouTube decoding and AI analysis run on Windows. The ZIP contains source/build workflow, not a precompiled APK. After a successful GitHub Actions build, download the APK artifact.

## Validation and release boundaries

The automated Python tests use fake broker adapters/terminal receipts and fixture frames/audio. They validate state transitions, evidence checks, no-duplicate handling and recovery logic; they do not prove that your broker account accepted an order. The MQL5 EA must be compiled with MetaEditor and verified against your installed IC Markets terminal. This build environment cannot run Windows PowerShell on build 14393 or submit real broker orders. Treat broker-side results in the order book/MT5 Journal as the authoritative external outcome.

## DEMO / REAL execution sounds

The dashboard includes **Fill sounds: ON** with two different offline-generated tones: a bright two-note DEMO chime and a lower three-note REAL alert. The alert is written only after a paper fill or broker/MT5 terminal-confirmed filled quantity; an order that is merely submitted or accepted but still unfilled does not sound. Entry fills, partial exits, full exits, protective-stop fills and emergency exits are journaled with their mode/broker/channel/order information where available. Keep the dashboard tab open, leave Fill sounds ON, and click/tap the dashboard once (for example, Start on a livestream) so the browser permits audio playback. Browser autoplay rules mean no sound can be guaranteed while the dashboard/browser is closed or before its first user interaction.


Windows installer diagnostics: Python model downloads and unittest runs are launched with stdout/stderr redirected to files via Start-Process. Benign Hugging Face warnings and normal unittest progress on stderr are not interpreted as PowerShell failures. The actual child-process exit code determines success. See WINDOWS_TEST_STDERR_FIX.txt.


## Database migration backup privacy

Before schema migration the backend makes and verifies a SQLite backup. POSIX systems use mode 0600. Windows uses `icacls` to remove inherited permissions and grant access only to the current Windows account, LocalSystem and local Administrators. If permission hardening or verification fails, migration stops rather than continuing with an exposed backup. Windows ACL command behavior is covered by a regression test; actual NTFS ACL application should be confirmed on the target PC.
### Windows repeat-start behavior

`START_QUANT_PILOT.bat` and `scripts/start_windows.ps1` are idempotent: when port 8000 already serves this QUANT PILOT build, they reuse it, verify/start the local Qwen service, and open the dashboard instead of attempting a second Uvicorn process. An unrelated listener is identified with PID/process details and is never terminated automatically.
