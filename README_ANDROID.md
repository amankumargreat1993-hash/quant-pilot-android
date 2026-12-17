# QUANT PILOT V5.6.0 — Multi-channel livestream and broker dashboard

Local FastAPI backend for Termux, an Android capture companion, direct YouTube livestream ingest and a phone-first dashboard. The original single-stream monitor remains available; the new multi-channel panel manages up to 50 saved channels and independent worker sessions.

## Multi-channel monitoring

- 50-channel catalogue, with independent session IDs, process, Gemini Live connection, audio/transcript, frame preview, review and status for each active channel.
- Screenshot-derived categories: NIFTY/BANKNIFTY options-only, MT5-only and one shared channel (`Live Trading With Karol`).
- The default active-worker limit is 4 for phone stability. The dashboard can raise it to 50 after device and API-capacity testing.
- User-added channel settings are stored in `backend/.multi_stream_channels.json`, excluded from Git and preserved across project updates.
- Start, stop one, stop all, view frame and inspect per-channel decisions from the top of the dashboard.

## Execution modes

- NIFTY/BANKNIFTY DEMO: uses the existing validated virtual-account path and configured broker quotes. It never submits broker orders.
- Zerodha / Angel One REAL account view: read-only. Broker order routes remain hard-locked in code; environment flags cannot release them.
- IC Markets MT5: a separate reviewer extracts explicit calls. The supplied MQL5 bridge releases only manually approved DEMO signals to an IC Markets MT5 desktop/VPS terminal. REAL MT5 execution is hard-locked in this version.

See [`MULTI_STREAMS_ICMARKETS_MT5.md`](MULTI_STREAMS_ICMARKETS_MT5.md) for the complete feature and API reference, and [`WINDOWS_MT5_SETUP.md`](WINDOWS_MT5_SETUP.md) for the Windows PC + Android phone connection walkthrough.

## MT5 platform requirement

The EA is `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5`. Compile and forward-test it in MetaEditor on an IC Markets DEMO account before enabling the bridge. MT5 mobile cannot host Expert Advisors; use the Windows desktop terminal or a Windows VPS, then monitor the same account from Android.

## Android capture APK

The APK is source code in `android_native_capture`; no compiled APK is included. GitHub Actions builds the debug APK. The build has not been performed locally in this environment.
