# QUANT PILOT V5.6.0 — validation report

## Passed in this build environment
- `python -m py_compile backend/*.py`
- `node --check` for every `backend/static/*.js` file
- `bash scripts/validate_source.sh` (Python/JavaScript syntax and source safety assertions)
- `python -m unittest discover -s tests -v`: 30 tests passed, including legacy NIFTY/BankNifty execution validation, direct ingest helpers, isolated multi-stream catalogue/session behavior, FastAPI API smoke tests, MT5 symbol/price and finite-number validation, IC Markets server identity, DEMO approval and REAL hard-lock behavior
- FastAPI TestClient verifies 34 screenshot-derived channels, 50-channel catalogue cap, setting the active worker limit to 50, adding a shared channel, server-stored MT5 review validation, duplicate-signal prevention, DEMO approval, REAL approval rejection (423), bridge claim/result flow and independent per-stream frames/transcripts/status
- `PLACED` is retained as a separate bridge status and is not presented as a confirmed fill/executed position
- The channel catalogue contains 14 prefilled YouTube channel `/live` links and a 34-channel category split (13 options-only, 20 MT5-only, 1 shared)
- `.gitignore` excludes local environment files, bridge/worker secrets, runtime channel/settings overrides, SQLite databases, per-stream logs, Python caches and Android build outputs

## Not validated / not claimed
- The MQL5 Expert Advisor has **not** been compiled in MetaEditor and has not been forward-tested on an IC Markets DEMO account. The terminal server-name guard is source-reviewed and unit-tested only; confirm the exact server label shown by your IC Markets terminal. The source is delivered for that next platform-specific verification step.
- IC Markets terminal connectivity, actual contract properties, lot-size calculations, spreads, fills, partial fills, stop/target enforcement, reconnection and restart recovery have not been verified against a real terminal/account.
- REAL MT5 execution remains hard-locked in code. NIFTY/BANKNIFTY REAL broker order routes remain hard-locked in code. No live orders were placed.
- Fifty simultaneous streams have not been run on a phone. The default concurrency is four; the UI permits up to 50 only after the host, network, YouTube availability and Gemini quotas/costs are assessed.
- No physical Moto G45 / Android 15 acceptance test or APK build was performed here. Native Android capture permissions, battery/thermal behavior and install experience remain unverified.
- No authenticated Gemini request or current YouTube live media resolution was performed against the user's accounts in this test environment. Prefilled channel URLs point to channel `/live` pages; a channel must actually be live and publicly accessible when started.

## Runtime and installation notes
- The existing single-stream dashboard and previous NIFTY/BANKNIFTY Demo paper path are preserved.
- Multi-stream runtime channel edits, concurrency settings, worker tokens, MT5 bridge tokens, per-channel SQLite state and logs are local runtime data and are intentionally excluded from the source archive.
- For IC Markets MT5, the EA runs on the MT5 Windows desktop terminal or a Windows VPS; the Android MT5 app cannot host an Expert Advisor.
- MetaTrader requires the operator to whitelist the backend URL for EA WebRequest. Use a private LAN/VPN and do not expose the unauthenticated local dashboard publicly.

## Packaging and GitHub delivery
- The prepared source archive must exclude `.env`, bridge/worker secrets, SQLite databases, runtime channel/settings JSON, logs, caches, `.venv`, Android build outputs and `.git` data.
- The connected GitHub integration rejected write operations with HTTP 403 in this environment, so no push/commit is claimed. The archive is the verified handoff; the repository owner must push from an authenticated local Git checkout.
