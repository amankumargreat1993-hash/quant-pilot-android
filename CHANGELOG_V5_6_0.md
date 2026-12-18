> Historical release notes only. Superseded by the current automatic DEMO/LIVE implementation documented in README.md.

# QUANT PILOT V5.6.0 — multi-channel and IC Markets MT5

## Added
- Up to 50 saved YouTube channel definitions, split into NIFTY/BANKNIFTY options and MT5 categories.
- The shared Live Trading With Karol entry is exposed in both market dropdowns.
- Fourteen screenshot-derived channel `/live` URLs prefilled; other names are retained with editable blank URLs until their canonical channel link can be verified.
- Independent process, frame, audio, transcript, Gemini Live connection, AI-review state, heartbeat and error/status view per channel/category instance.
- Dashboard settings for active worker concurrency from 1 to 50; default is 4 for mobile resource safety.
- MT5-specific symbol-aware review and an operator-controlled DEMO approval queue.
- IC Markets MT5 MQL5 desktop/VPS Expert Advisor source, authenticated bridge, risk/quote checks, SL/TP verification and explicit PLACED-versus-EXECUTED reporting.
- Runtime-safe channel/settings/secret persistence and a source validation GitHub Actions workflow.

## Preserved
- Existing single-stream monitoring, direct YouTube ingest, NIFTY/BANKNIFTY DEMO paper engine, Zerodha/Angel One broker adapters, account views, journal and Android companion sources remain in the project.
- Existing real broker order routes remain locked.

## Safety / verification status
- The MT5 bridge releases dashboard-approved DEMO signals only. REAL MT5 execution is hard-locked in both backend and EA.
- A `PLACED` broker response is not treated as a confirmed position fill.
- The MQL5 source still needs MetaEditor compilation and IC Markets DEMO terminal forward-testing. No real-money release is claimed.
- 30 Python unit/API tests, Python compile checks, JavaScript syntax checks and source-safety validation passed in the current build environment.
- No 50-stream device load test, Android APK build or physical-device acceptance test was performed.
