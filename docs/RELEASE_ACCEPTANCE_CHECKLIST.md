# V5.7.0 acceptance checklist

## Android / Termux

- [ ] Back up the current SQLite database and runtime channel/settings/secrets.
- [ ] Install Python, FFmpeg, Deno, yt-dlp and `backend/requirements.txt` dependencies.
- [ ] Set Gemini and optional broker credentials only in local `backend/.env`.
- [ ] Start via `bash scripts/start_backend.sh`; verify `/api/health` reports version 5.7.0, direct ingest mode and remote-dashboard phone role.
- [ ] Open dashboard in Chrome and add to home screen.
- [ ] Test one publicly available livestream and verify audio transcript, frame preview, stream heartbeat and stop behaviour.
- [ ] Test two concurrent streams, then 4 only after measuring temperature, memory, battery and bandwidth.
- [ ] Reboot/reconnect and verify worker status and presenter instruction duplicate handling.

## Presenter-command / NSE Demo

- [ ] Verify historical recap, hypothetical example, negation, commentary, low-confidence extraction, ambiguity, contradiction and wrong underlying all fail closed.
- [ ] Verify an AI `REVIEW_SIGNAL` by itself never changes a paper position.
- [ ] In Demo, validate one explicit current presenter entry and confirm fresh broker REST quote, contract/lot size, risk cap and duplicate protection.
- [ ] Verify tighten-only stop modification, target modification, whole-lot partial exit, full exit, exact same-session cancellation, audit events and P&L.
- [ ] Restart backend after entry persistence and verify instruction receipt reconciliation does not create another position.

## IC Markets MT5 Demo (Windows PC)

- [ ] Compile `ICMarkets_QuantPilot_Bridge.mq5` in MetaEditor and resolve compiler errors.
- [ ] Connect only to the exact IC Markets Demo server; verify bridge connection on dashboard.
- [ ] Verify exact chart symbol, contract/tick/volume settings, spread, deviation and margin constraints.
- [ ] Confirm AI review alone cannot queue; only a current exact-symbol presenter ENTRY can be manually Demo-approved.
- [ ] Test market fill, `PLACED`, rejected order, partial fill, protective SL/TP, duplicate replay, terminal restart, network loss/recovery and unknown timeout reconciliation.
- [ ] Verify actual position/order/deal ticket and exact filled quantity before the ledger becomes EXECUTED.

## Release safety

- [ ] Keep real NSE orders and MT5 real execution disabled.
- [ ] Complete at least one month of Demo observation and a separate strategy/performance review.
- [ ] Review all source, logs, runtime files and Git staging list for secrets before push.
- [ ] Confirm GitHub CI, commit SHA and pull request before merging to `main`.
