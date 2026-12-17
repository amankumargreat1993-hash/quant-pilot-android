# QUANT PILOT V5.7.0 — validation report

## Passed in this build environment

- `python -m py_compile backend/*.py tests/*.py`
- `node --check` for every `backend/static/*.js` file
- `bash scripts/validate_source.sh`
- `git diff --cached --check` in a temporary local Git index after whitespace cleanup
- `python -m unittest discover -s tests -v`: **93 tests passed**
- Tests cover legacy execution safety, presenter extraction and validation, exact transcript identity across punctuation/Hindi, persistent instruction storage, reconnect duplicate suppression, crash recovery, NSE Demo lifecycle, SQLite backup/integrity behaviour, multi-stream API and concurrency limits, direct ingest helpers, and MT5 queue/bridge behaviour.
- MT5 API tests prove an AI review by itself cannot queue a trade; a validated exact-symbol presenter instruction is required, and a separate manual Demo approval is required.
- `PLACED` is retained as a separate state and is not presented as a confirmed fill or an executed presenter instruction.
- Live NSE broker orders and MT5 REAL execution remain locked in code. Environment settings cannot release them.

## Warnings and limitations

- The first test pass exposed SQLite resource warnings in test helpers (not application runtime connections). The test helpers were updated to explicitly commit/rollback and close handles. The final full suite ran with `PYTHONWARNINGS=always` and `tracemalloc`; no `ResourceWarning`, failures or errors were emitted.
- No MetaEditor installation is available in this environment; the `.mq5` EA has not been compiled here.
- No IC Markets Demo terminal/account was available for forward tests of contract specifications, volume sizing, actual order acceptance/fills, protective SL/TP, partial fills, delayed fills or terminal reconnect behaviour.
- An MT5 `PLACED` response means the terminal accepted a request; it is not a verified fill. The supplied EA does not yet provide a fully tested asynchronous fill/reconnect reconciliation implementation. Manual MT5 order/position verification is required and unattended MT5 execution is not accepted.
- No physical Android 15/Moto G45 acceptance, Termux background/wake-lock test, APK build/install or long multi-stream stability test was performed here.
- No authenticated request against the user's Gemini, YouTube, Zerodha or Angel One accounts was performed. Channel URLs must be publicly accessible and actually live when used.
- 50 is the saved-channel catalogue size. Active concurrency is hard-capped at 8, defaults to 4, and has not been stress-tested at 8 on the phone.

## Packaging and GitHub

- The source package must omit `.env`, API keys, bridge secrets, local channel/settings overrides, SQLite databases, logs, Python caches, virtual environments, Android build outputs and `.git` data.
- The connected GitHub integration previously returned HTTP 403 on contents write. A successful GitHub commit or push must not be claimed unless a later write and branch-ref update are confirmed. The release archive and local commands can be used from an authenticated local checkout if GitHub writes remain unavailable.
