> Historical release notes only. Superseded by the current automatic DEMO/LIVE implementation documented in README.md.

# QUANT PILOT V5.7.0 — Presenter-gated Demo and release hardening

- Added a durable presenter instruction ledger with stable segment identity, transcript evidence, confidence/current/explicit/ambiguity checks, audit events, duplicate suppression and restart recovery.
- Separated advisory AI market reviews from presenter authority. A general `REVIEW_SIGNAL` cannot authorize an NSE paper entry or enter the MT5 queue.
- Added NSE paper lifecycle commands: tighter stop modification, target modification, whole-lot partial exit, full exit and exact same-session pending instruction cancellation.
- Added deterministic receipt recovery for the crash window after a paper trade is written but before the presenter ledger receipt commits.
- Added database pre-migration integrity checks and verified private backups for additive schema migrations.
- Restricted MT5 Demo queue creation to a validated exact-symbol presenter ENTRY and separate manual Demo approval.
- Restricted active multi-stream workers to 1–8 (default 4) while retaining a catalogue of up to 50 saved channels.
- Updated dashboard and docs to identify Android as the remote controller and yt-dlp + FFmpeg as the direct YouTube ingest path.
- Kept NSE broker order routes and MT5 REAL execution hard-locked.

## External acceptance still required

The MQL5 EA has not been compiled in MetaEditor or forward-tested on the actual IC Markets Demo terminal. Its `PLACED` result is intentionally not treated as a fill; delayed/partial-fill/reconnect reconciliation needs terminal-side implementation and acceptance. Physical Android installation, PWA acceptance, actual API account login and live YouTube/Gemini connectivity are not claimed complete.
