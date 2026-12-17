# QUANT PILOT 5.6.0 — Multi-channel monitoring and IC Markets MT5 bridge

## What was added

- A channel catalogue supports **up to 50 saved YouTube channels**.
- Each active channel/category pair gets a separate worker process, YouTube resolver, FFmpeg audio/video pipeline, Gemini Live websocket, transcript, review session, frame buffer, heartbeat, log and dashboard status.
- A channel classified as `BOTH` appears in both the NIFTY/BANKNIFTY and MT5 dropdowns. It creates two isolated sessions if the operator starts both categories.
- Channels can be added/edited by saving the same channel name with its YouTube URL, categories and default underlying/symbol. New channels can be added later without a code change.
- The hard catalogue and concurrency limits are both 50. The default active limit is **4 simultaneous workers** for Android/Termux stability. The dashboard can raise it up to 50; the practical limit depends on device CPU/RAM/thermal behaviour, network, YouTube stream availability, Gemini account quotas and costs. Raising the number does not guarantee that a phone can sustain 50 simultaneous streams.
- The NIFTY/BANKNIFTY processing path retains the existing advisory review and validated DEMO paper-execution checks. Its asset-match gate still forces `NO_TRADE` when source asset and selected index differ.
- MT5 streams use a separate prompt and MT5-symbol-specific review endpoint. They do not get interpreted as NIFTY option calls.
- A manual IC Markets MT5 approval queue and an MQL5 Expert Advisor bridge are included. The EA accepts only dashboard-approved **DEMO** signals in this release. It also requires the terminal server label to contain `ICMarkets`. A REAL/CONTEST account or non-IC Markets server is rejected by both the EA and backend.

## Channel catalogue from the screenshots

The supplied screenshots were used to classify 34 unique channel entries: 13 options-only, 20 MT5-only and one shared channel. `Live Trading With Karol` is in both categories. Fourteen direct channel `/live` URLs are prefilled after channel-level verification: TRADING CAFE INDIA, The Chartistt, Trade Circuit, Trade With Rakhi, Live Trading With Karol, Trading Ideas advisory, Tradingfemme2.0, TRADDER VVIPUL, Hitesh Nanwani, Bullish Bull Master, Daily Trading Tips, ForexLia, Gold Trading Lab and Shivam William. The remaining screenshot names are present with blank URLs where a canonical channel URL could not be verified confidently. Channel `/live` URLs resolve to a current livestream only while that channel has a publicly accessible live stream; verify the channel and symbol before starting it.

Prefilled URLs:

| Channel | Category | YouTube channel/live URL |
|---|---|---|
| TRADING CAFE INDIA | NIFTY/BANKNIFTY | https://www.youtube.com/@TRADINGCAFEINDIA/live |
| The Chartistt | NIFTY/BANKNIFTY | https://www.youtube.com/channel/UCuihMZ4XSl-1NGnoD8vWrnw/live |
| Trading Ideas advisory | NIFTY/BANKNIFTY | https://www.youtube.com/@tradingideas2427/live |
| Trade Circuit | NIFTY/BANKNIFTY | https://www.youtube.com/@trade_circuit_live/live |
| Tradingfemme2.0 | NIFTY/BANKNIFTY | https://www.youtube.com/@Tradingfemme2.0/live |
| TRADDER VVIPUL | NIFTY/BANKNIFTY | https://www.youtube.com/@traddervvipul/live |
| Hitesh Nanwani | NIFTY/BANKNIFTY | https://www.youtube.com/@Hiteshnanwanilive/live |
| Live Trading With Karol | BOTH | https://www.youtube.com/@livetradingwithkarol/live |
| Bullish Bull Master | MT5 | https://www.youtube.com/channel/UCJsIlba0RSbBo7_zBC8b6Ig/live |
| Trade With Rakhi | MT5 | https://www.youtube.com/@Tradewithrakhi/live |
| Shivam William | MT5 | https://www.youtube.com/channel/UCJ8Ol-89ISk4NIAtS8HLXQw/live |
| Daily Trading Tips | MT5 | https://www.youtube.com/@DTradingTips/live |
| ForexLia | MT5 | https://www.youtube.com/@forexlia/live |
| Gold Trading Lab | MT5 | https://www.youtube.com/channel/UC7p7C3cgRx8I13RE4sRpG7A/live |

The catalogue is `backend/static/stream-catalog.json`. User edits are written to `backend/.multi_stream_channels.json`, not back to the shipped static defaults. This prevents tomorrow's user-added channels from being overwritten by a project update.

## Start the multi-stream backend (Termux)

The project continues to use the existing local FastAPI backend. Stop any old single direct-stream process and start the backend from the project root:

```bash
cd ~/quant-pilot-android-main/backend
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python; fi
"$PY" -m uvicorn main:app --host 127.0.0.1 --port 8000 --log-level info
```

Open `http://127.0.0.1:8000` in Chrome. Use **Multi-channel live monitor** at the top of the dashboard. Select `NIFTY / BANKNIFTY options` or `MetaTrader 5 · IC Markets`, choose a channel, confirm its URL and symbol, then start it. Start other channels the same way. Each is managed separately. `Stop selected` affects one worker; `Stop all` stops the active multi-stream workers.

For the MT5 terminal on a separate Windows PC/VPS to reach a backend hosted on the phone, `127.0.0.1` is not reachable from that PC. Put both machines on a private LAN/VPN and bind the backend to the phone's private LAN interface (for example `--host 0.0.0.0`), restrict firewall access to the trusted terminal, and use a private encrypted VPN for off-LAN operation. **Do not expose the unauthenticated dashboard/backend directly to the public internet.** Configure `QUANT_PILOT_API_BASE` to the reachable trusted base URL before starting the backend/workers.

## Resource and speed guidance

- Dashboard list and counters refresh every 2.5 seconds.
- Multi-stream defaults are 1 dashboard frame/sec, 0.5 Gemini video frames/sec, 960 px maximum side, JPEG quality 78 and one structured review every 15 seconds per worker.
- These defaults reduce mobile load; changing frame rates does not force Gemini to reason faster.
- A separate Gemini Live session is used for every running stream. Fifty streams can mean 50 concurrent live model sessions plus FFmpeg and YouTube network traffic. Verify provider session limits and billing before raising the active limit. Start with 2–4 streams on a phone and scale cautiously. A desktop/VPS class host is more appropriate for large concurrency.
- YouTube must allow the account to access the livestream. No private/member-only/DRM restrictions are bypassed.

## IC Markets MT5 — what the bridge does

The screenshot channels in the MT5 category produce a transcript and an AI review for the selected exact terminal symbol (for example `XAUUSD`, `BTCUSD`, `USDJPY`, or the broker's actual suffix-bearing symbol). A signal only becomes a candidate when the reviewer sees a current explicit call with a matching symbol, BUY/SELL direction, entry, SL, TP, valid price geometry and at least 90% reading confidence. The dashboard's **Queue for MT5 demo** button creates a review item. The operator must select **Approve DEMO** before the EA can receive it.

The EA source is `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5`:

1. Run MetaTrader 5 desktop on Windows or a Windows VPS, logged into the IC Markets MT5 DEMO account.
2. Copy the `.mq5` file to `File → Open Data Folder → MQL5 → Experts`, open it in MetaEditor and compile with F7.
3. In MT5 `Tools → Options → Expert Advisors`, allow WebRequest for the exact backend base URL. MetaTrader requires the operator to whitelist the server URL; WebRequest is a synchronous request and is only available to EAs/scripts (not indicators or Strategy Tester).
4. Set the EA's `InpBackendBaseUrl` and `InpBridgeToken` inputs. `QP_MT5_BRIDGE_TOKEN` in `backend/.env` and the EA input must match. Keep the token private. If the environment variable is omitted, the backend creates a random token file at `backend/.mt5_bridge_secret`; do not commit it.
5. Attach the EA to the exact IC Markets symbol chart. The chart symbol must match the signal exactly; suffixes are not guessed. Set risk, deviation and spread inputs conservatively for the symbol's contract specification. The EA default risk budget is 0.25% of current equity per trade and the default daily loss pause is 2%; verify both against your personal test plan.
6. First run only on DEMO. Approve a test item in the dashboard, inspect MT5 Experts/Journal, broker order history, position SL/TP and backend queue result. Verify order sizing, tick value, min lot/step, stops level, spread and slippage for the precise IC Markets server/account. A broker response of `PLACED` is not treated as a confirmed fill; verify it in the terminal.

The EA sizes volume using `OrderCalcProfit` and account equity, rounds volume downward to the broker's step, and refuses a minimum lot that would exceed the configured nominal price-risk budget. That estimate does not guarantee a maximum realized loss: spread changes, slippage, gaps, commissions and execution conditions can increase actual loss. It sends SL and TP with the initial market request and checks that both are present on the resulting position; if not, it requests a close and reports a failure. It limits positions by symbol/magic and checks exact symbol, quote deviation, spread and price geometry. This is a first integration version, not a substitute for monitoring the terminal and broker account.

### REAL execution status — intentionally locked

`REAL` MT5 execution is **not enabled** in this release. The API rejects LIVE approvals and the EA refuses non-DEMO account mode, irrespective of the `InpEnableRealTrading` input. Enabling real execution requires successful MetaEditor compilation, IC Markets demo forward tests, observed fill/partial-fill behaviour on the actual account type, restart/reconnect recovery, exit coordination, duplicate and stale-signal handling, and an independent acceptance test. Do not edit the code lock or try to bypass it with an environment variable. No order is submitted to a REAL account by this release.

### Important MT5 platform limitation

MetaTrader 5 Expert Advisors run in the desktop terminal/VPS, not inside the MT5 Android app. The phone can monitor the account and use the QUANT PILOT dashboard, while the terminal EA runs on a separate Windows PC/VPS. The terminal must remain connected for the EA to poll and react.

## Environment variables

Optional settings in `backend/.env`:

```dotenv
# Optional maximum concurrent multi-stream workers: 1–50. Dashboard can also set it.
QP_MAX_ACTIVE_STREAMS=4
QP_MULTI_STREAM_FPS=1
QP_MULTI_GEMINI_FPS=0.5
QP_MULTI_MAX_SIDE=960
QP_MULTI_JPEG_QUALITY=78
QP_MULTI_REVIEW_SECONDS=15
QP_MT5_BRIDGE_TOKEN=replace_with_a_long_random_private_token
```

Do not commit `.env`, bridge tokens, generated secret files, per-channel logs, runtime channel overrides or the SQLite database.

## API endpoints

- `GET /api/multi-streams/catalog` — saved catalogue and 50-channel hard limit.
- `POST /api/multi-streams/channels` — add/edit a channel.
- `DELETE /api/multi-streams/channels/{channel_id}` — remove an inactive channel.
- `POST /api/multi-streams/start` — start one channel/category worker.
- `POST /api/multi-streams/instances/{stream_id}/stop` — stop one worker.
- `POST /api/multi-streams/stop-all` — stop all managed workers.
- `GET /api/multi-streams/status` — per-channel health, counters, decision and preview availability.
- `POST /api/analyze-mt5-stream` — MT5-specific review (no order side effects).
- `GET /api/mt5/signals` — MT5 approval queue.
- `POST /api/mt5/signals` — create a candidate from a validated current MT5 review.
- `POST /api/mt5/signals/{id}/approve` — approve DEMO only.
- `GET /api/mt5/bridge/next.txt` and `POST /api/mt5/bridge/result` — authenticated EA bridge.

The internal multi-stream worker token is generated locally. The MT5 bridge uses a distinct secret. Neither token is returned by status routes.

## Validation and limitations

The Python/JavaScript unit tests exercise catalogue bounds, URL validation, category duplication, per-market session IDs, MT5 signal geometry and hard locks. This environment does not include MetaEditor or an IC Markets terminal; the EA must be compiled and forward-tested on the actual IC Markets MT5 DEMO server before use. The project does not guarantee YouTube uptime, Gemini quotas, fills, trading performance or profitability.
