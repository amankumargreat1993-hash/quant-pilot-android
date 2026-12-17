# QUANT PILOT V5.7.0 — Multi-stream monitoring and IC Markets MT5 bridge

## Channel catalogue and worker isolation

- The catalogue supports up to **50 saved YouTube channels**; the active worker limit is **1–8**, default **4**.
- Each active channel/category pair gets its own worker process, YouTube resolver, FFmpeg audio/video pipeline, Gemini Live connection, transcript sequence, review state, presenter instruction ledger, frame buffer, heartbeat, status and log.
- A channel marked `BOTH` appears in both dropdowns. Starting it in NSE and MT5 produces two separate sessions. It does not share transcript, prompt, frame buffer, instruction state or execution context.
- User-added channels and local settings are stored under `backend/.multi_stream_channels.json` and `backend/.multi_stream_settings.json`; they are excluded from Git.
- The 50-channel catalogue is not a capacity promise. Start with one worker and raise to 2–4 only after observing CPU, RAM, temperature, battery, network, Gemini quotas and costs. The hard code limit is 8; no sustained 8-stream Android stress test is claimed.

The shipped channel list originates from the user's screenshots. Some entries may not have a verified canonical YouTube URL; check the exact channel and that the livestream is public and currently live before starting it. The catalogue is `backend/static/stream-catalog.json`.

## Android/Termux workflow

The phone is the backend host and remote browser controller. Direct stream ingest uses `yt-dlp` and FFmpeg in Termux; the phone does not play or screen-capture the YouTube stream and does not rely on its microphone for this workflow.

Start the backend:

```bash
cd ~/quant-pilot-android-main
bash scripts/start_backend.sh
```

Open `http://127.0.0.1:8000` in Chrome. Choose the market category, saved channel, NSE underlying or exact MT5 symbol and start the worker. Stop one or all workers from the dashboard. Use `bash scripts/backend_status.sh` for health, `bash scripts/stream_status.sh` for standalone-helper information, and `bash scripts/stop_stream.sh` for the standalone worker.

For the Windows MT5 terminal to reach the phone backend over a trusted private LAN, stop the existing Uvicorn server with CTRL+C and start it bound to the phone LAN interface:

```bash
cd ~/quant-pilot-android-main
QP_BIND_HOST=0.0.0.0 bash scripts/start_backend.sh
```

Use a trusted private Wi-Fi/VPN, firewall restrictions and the token-authenticated MT5 bridge. Do not port-forward or publicly expose the dashboard/backend. The unauthenticated browser dashboard is intended to remain on the trusted local network.

## Two separate market domains

### NIFTY / BANKNIFTY options

- Use the Zerodha Kite or Angel One adapter only for the selected India index.
- Resolve contracts using the current instrument master. Require exact expiry/strike/CE-or-PE, option token and lot size; refresh quote from broker REST before opening or lifecycle changes.
- Only long BUY CE/BUY PE entries are supported by the current Demo executor. SELL-to-open is rejected.
- Risk sizing uses the configured `MAX_RISK_PER_TRADE`, estimated costs and a bounded requested-lot count. Duplicate open symbol/broker positions and excess open-position count are blocked.

### IC Markets MT5

- A separate MT5 stream prompt reviews the exact Market Watch symbol (examples XAUUSD and BTCUSD only if those exact names exist at the broker).
- AI market review is advisory. It never creates an MT5 queue item.
- The presenter command validator must independently confirm a current, explicit, unambiguous spoken ENTRY, matching exact symbol, complete BUY/SELL entry/SL/TP geometry, transcript evidence and confidence threshold.
- The dashboard offers **Queue presenter call for MT5 DEMO** only for a `VALIDATED` MT5 presenter ENTRY in that stream's durable ledger.
- The operator must inspect and click **Approve DEMO**. Backend queue and EA require Demo mode plus IC Markets server identity.

## Presenter instruction ledger and safeguards

The general Gemini reviewer answers what it sees/hears. It is not the execution authority. A distinct structured presenter-command extractor is validated again server-side against the exact transcript segment and market/session identity. Historical recap, hypothetical, quoted, negated, ambiguous, conflicting, stale, incomplete or low-confidence commands are blocked or left WAITING.

The persistent ledger stores the segment identity, transcript evidence, validated payload, status transitions and receipts. Stable identity suppresses retransmission duplicates; semantic fingerprint suppression catches replay across reconnects. Restart recovery moves ambiguous in-flight instructions to WAITING rather than retrying blindly. A receipt is required before an instruction becomes EXECUTED.

For NSE Demo paper positions, supported presenter lifecycle includes:

- `ENTRY`: validated long CE/PE paper entry with fresh broker quote, risk sizing and duplicate protection.
- `MODIFY_SL`: tightening only; moving the stop farther away is rejected.
- `MODIFY_TARGET`: new target must remain valid relative to the fresh quote.
- `PARTIAL_EXIT`: positive whole-lot quantity that leaves an open remainder; exit fill and realized P&L are stored.
- `FULL_EXIT`: close the remaining paper quantity and combine prior partial realized P&L.
- `CANCEL`: cancel the exact pending instruction from the same stream session only.

All NSE position changes above are simulated paper actions, not broker orders.

## MT5 bridge lifecycle boundary

The EA source is `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5`. It checks IC Markets server identity, actual terminal DEMO mode, exact chart symbol, fresh tick, spread/deviation, risk volume and protective SL/TP. It submits SL/TP in the order request and reports `EXECUTED` only when an immediate position is found and both protective SL and TP are nonzero.

`PLACED` is intentionally a distinct unfilled/in-progress state. The current EA does not yet provide a fully compiled and validated asynchronous fill/partial-fill/reconnect reconciliation callback for every terminal scenario. Manually verify order history, fills, volume and SL/TP when the result is `PLACED`; do not assume completion or run the MT5 path unattended until this acceptance gap is closed on the actual IC Markets Demo terminal.

## Real-money execution

NSE broker order routes and MT5 REAL execution are **hard-locked** in this version. Environment variables, dashboard settings and EA inputs cannot enable them. Keep the project in Demo for at least one month; do not edit or bypass the code lock.

## API endpoints

- `GET /api/multi-streams/catalog` — saved channel catalogue and market categories.
- `GET /api/multi-streams/status` — active sessions and independent worker statuses.
- `POST /api/multi-streams/settings` — active concurrency setting (1–8 only).
- `POST /api/multi-streams/instances/{stream_id}/start` and `/stop` — start/stop one category session.
- `POST /api/multi-streams/stop-all` — stop active multi-stream workers.
- `GET /api/presenter/instructions` — persisted presenter command ledger.
- `GET /api/mt5/signals` — MT5 Demo approval queue.
- `POST /api/mt5/signals` — requires `source_session_id` plus exact `source_instruction_id` from a validated presenter ENTRY; AI review payload is not accepted as authority.
- `POST /api/mt5/signals/{id}/approve` — explicit Demo approval only.
- `/api/mt5/bridge/next.txt` and `/api/mt5/bridge/result` — token-authenticated terminal bridge.

## Local state and secret handling

Never commit `.env`, the Gemini/broker credentials, `.multi_stream_secret`, `.mt5_bridge_secret`, local channel/settings JSON, SQLite database, migration backups, logs, Python caches, venvs, or Android build outputs. Keep the Windows terminal connected over private LAN/VPN and never share bridge secrets in chat or screenshots.
