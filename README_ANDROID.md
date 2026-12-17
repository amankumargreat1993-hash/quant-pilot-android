# QUANT PILOT V5.7.0 — Android Termux stream engine and dashboard

**Project owner: Aman Kumar**

QUANT PILOT is a phone-first dashboard and local Termux backend for independent YouTube livestream monitoring, presenter-instruction validation, NIFTY/BANKNIFTY options Demo paper trading, and a separately gated IC Markets MT5 Demo bridge.

## Device roles

- **Android phone:** Termux runs the backend and direct livestream ingestion. Chrome is the dashboard/controller; add the dashboard to the home screen as a PWA. The phone does not need to play YouTube and does not capture its own screen.
- **Windows PC:** IC Markets MT5 desktop runs `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5`. The Expert Advisor is not supported by MT5 mobile.
- **Android MT5 app:** account/position monitoring only.

## Direct livestream ingest

The Termux worker uses `yt-dlp` to resolve publicly accessible YouTube streams and FFmpeg to split audio/video. Each stream gets an isolated worker, Gemini Live session, transcript, frame buffer, presenter ledger, status, and log. No Android MediaProjection or microphone capture is required for this operating path.

The catalogue supports **50 saved channels**. It allows **1–8 active workers**, defaults to **4**, and should be scaled slowly after measuring device CPU, memory, heat, bandwidth, model-session quotas and provider costs. Fifty saved channels does not mean fifty concurrent streams.

## Trading domains and release controls

**NIFTY / BANKNIFTY:** uses Zerodha Kite or Angel One market-data adapters for fresh contract/quote checks. Only explicit, current, unambiguous presenter commands independently validated against the transcript can authorize the Demo paper path. AI `REVIEW_SIGNAL`, pattern recognition, OI/PCR or confidence scores alone are advisory and cannot authorize an entry. The supported Demo lifecycle includes ENTRY, tighter stop modification, target modification, whole-lot partial exit, full exit, and exact same-session pending-instruction cancellation. The configured risk limits are read from `backend/.env`.

**IC Markets MT5:** separate stream prompt and exact-symbol validation. A validated presenter ENTRY is placed in a manual Demo approval queue. The Windows EA only accepts an approved signal from an IC Markets DEMO terminal, and submits protective SL/TP with the market order request. AI review alone cannot queue or release a trade.

**Real-money execution is hard-locked** for NSE broker orders and MT5 in this release. Setting environment flags cannot release it. Run Demo for at least one month and do not edit the lock. `PLACED` in the MT5 bridge means the terminal accepted a request; it is not proof of a fill. The MQL5 source has not been compiled or tested in the user's actual MetaEditor/IC Markets terminal in this environment.

## Install / start on Android

See [`STREAM_INGEST_TERMUX.md`](STREAM_INGEST_TERMUX.md) for the Termux install, FFmpeg/yt-dlp/Deno dependencies, API key setup, start/stop/status commands, and dashboard address. The project has a FastAPI backend under `backend/` and browser dashboard under `backend/static/`.

For Windows MT5 networking and EA setup, see [`WINDOWS_MT5_SETUP.md`](WINDOWS_MT5_SETUP.md). For the full multi-stream and bridge reference, see [`MULTI_STREAMS_ICMARKETS_MT5.md`](MULTI_STREAMS_ICMARKETS_MT5.md).

## Security and data preservation

Never commit `backend/.env`, bridge secrets, stream tokens, local channel/settings overrides, SQLite databases, logs, or credentials. Runtime files are user data and must be preserved when updating the source. Use a private LAN/VPN for the Windows MT5 bridge; do not expose the unauthenticated dashboard/backend to the public internet.

## Validation status

The source validation script, Python compilation, browser JavaScript syntax checks, and 93 automated tests passed in the build environment. See [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md) and [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md). Real Android-device acceptance, APK build/install, MetaEditor compilation, IC Markets Demo forward testing, broker adapter login, and live YouTube/Gemini account connectivity remain external acceptance tests; they are not claimed complete.
