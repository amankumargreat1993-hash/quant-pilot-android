# QUANT PILOT — CANONICAL MASTER PROJECT PROMPT

**Owner:** Aman Kumar<br>
**Repository:** https://github.com/amankumargreat1993-hash/quant-pilot-android<br>
**Target:** Windows 10 x64 build 14393, Intel Core i3-7100 (2 cores / 4 threads), 8 GB RAM<br>
**Local inference:** llama.cpp CPU, Qwen3-VL 2B Q4_K_M + Q8 mmproj, Faster-Whisper base int8<br>
**Resource rule:** up to 50 saved channels; hard capture ceiling 10 concurrent feeds total (maximum 5 NSE_OPTIONS + 5 MT5), subject to live CPU/RAM admission limits. All feeds share one Qwen vision lane and one Whisper lane with staggered reviews; this is not ten simultaneous real-time AI analysts. Never downscale a selected video below 480p; reject streams without verified 480p+ video.

## Mission

Maintain QUANT PILOT as a real existing product, not a demo rewrite. Preserve existing user data, private settings, secrets, Android remote-monitor source, broker integrations, YouTube discovery, trade journal, API routes and recovery state. Deliver source, tests, Windows installer, start/stop/watchdog scripts, MT5 EA, Android monitor source/workflow, documentation and this prompt in a single ZIP. The project supports automatic DEMO and LIVE order routing with no per-trade manual approval after the operator selects the global mode/broker and starts a detected stream.

## Markets and broker isolation

### Zerodha Kite and Angel One SmartAPI

Support NIFTY and BANKNIFTY long CE/PE option buying using each broker's own instrument master, token, quote and order adapter. Verify underlying, expiry, strike, option type, lot size, tick size, symbol/token mapping, LTP timestamp, spread and quantity. Never mix NIFTY and BANKNIFTY contracts or broker order IDs. Do not add option selling without a separately validated strategy scope.

DEMO uses the internal paper ledger; it does not submit to an exchange sandbox. LIVE mode submits automatically to the selected authenticated broker. Use a durable instruction ID and stable broker tag. Do not count order submission as a fill. Reconcile the order book, filled quantity and average price before recording an open position. Cancel and confirm any unfilled remainder before setting protection for the confirmed quantity.

### IC Markets MetaTrader 5

Use the Windows MT5 terminal and `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5`. Require an IC Markets server identity, exact selected symbol as shown in Market Watch (including broker suffix), fresh tick, correct DEMO/REAL account mode and exact terminal position ticket. Do not guess symbols or route one stream's instruction to another ticket. Use terminal metadata for tick size/value, contract size, volume minimum/step, stop/freeze level, margin, fill mode and spread.

Presenter entries and lifecycle actions enter an automatic ready queue without a manual trade approval state. The EA polls the backend, checks the actual account mode, symbol, magic number, ticket and risk, sends the order synchronously, checks trade-server return codes and reports broker-confirmed state. PLACED means accepted/pending, not filled. Reconcile eventual fills from the terminal; attach EA to every exact symbol chart it must manage. `InpAllowRealAccounts` and backend `MT5_REAL_EXECUTION_RELEASED` enable matching LIVE account mode; they do not bypass symbol, server, account-mode or risk validations.

## Automatic trade lifecycle

For Zerodha and Angel One, use the durable `BrokerAutoExecution` state machine for LIVE trades and the paper manager for DEMO. Manage: initial protective SL/TP; break-even; profit trailing; whole-lot partial exit; target/SL/full exit; presenter MODIFY_SL/MODIFY_TARGET/PARTIAL_EXIT/FULL_EXIT; order history; realised/floating P&L; event journal. Current default R-based management: partial book at +1.5R when a valid residual whole-lot quantity exists, break-even at +1R, +0.5R stop ratchet at +2R, 1R trailing distance after +2.5R and full exit at target. Every stop modification must tighten protection, respect current quote and actual tick size.

For MT5, manage the exact position ticket with broker-side initial SL/TP, automatic break-even/trailing, partial close and full close. Handle hedging and netting account semantics. Check retcodes and reread the ticket/volume/SL/TP after every lifecycle operation. Persist EA state in terminal GlobalVariables and reconcile position snapshots after EA/backend restart.

Protective-stop and order recovery are first-class: confirm fills before protection; if a stop is rejected/cancelled without fills, restore protection before normal management; reconcile partial stop fills and confirm old stop cancellation before replacing; use stable tags and durable pending exit intent; query broker order history after a lost response; never blindly resubmit an ambiguous entry/exit; restore SL for a residual position after a partial exit; surface `CRITICAL_RECOVERY` and stop new entries whenever broker state or protection is uncertain. Restart recovery must reuse the same order tag/ticket and not duplicate action.

## Video-first AI decision pipeline

Different presenters use TradingView/MT5 charts, annotations, red/green zones, labels, side panels, order books, trade cards and Excel/Google Sheets. Do not assume a single screen layout or colour semantics. Review up to four recent frames chronologically, identify the active symbol/chart and current trade panel, and let the newest frame determine current values. Keep layout-only profiles per channel; never carry old prices, SLs, TPs or calls forward. Any current entry must cite recent frame evidence for symbol, direction, entry, SL and TP, including the literal observed value; the backend compares that literal with the extracted value. Missing, stale, ambiguous or mismatched values mean WAIT/NO_TRADE.

Video/chart is primary. Transcribe presenter Hindi/English/Hinglish audio independently; align it to the exact current YouTube video ID and compare entry, SL, TP, direction, symbol and every lifecycle instruction against the current visual state. Audio cannot fill missing chart values. Lifecycle audio commands require a fresh same-symbol live visual chart, exact source feed and unique position/ticket. Explicit contradictions suppress the action. A visible trade log may support a decision only when its current row, symbol, timestamp/status and values agree with the newest chart; historical rows cannot authorise entries.

Ads, unrelated content, reconnect mismatches, stale frames and unknown content state force WAIT and suspend new entries. The supported YouTube player API does not provide a skip-ad command; do not use browser hacks to click platform ad controls. Resume only after current live market content is confirmed again.

## YouTube search and livestream automation

Run the following exact public-live search presets plus user custom query every 15 minutes:

1. `NIFTY BANKNIFTY OPTION BUYING LIVE`
2. `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`
3. `GOLD BTCUSD TRADING LIVE`
4. `FOREX GOLD BTCUSD TRADING LIVE`

Resolve channel URLs, handles, IDs and exact unique names to a current live video. Save up to 50 channel definitions. Automatically add new live results to the dashboard; for each query, prefer up to five public current livestreams with at least 500 concurrent viewers, sorted by concurrent viewers. If any qualify, return only qualifying streams (do not pad with under-500 results). Only when none reach 500, fall back to the top five current-live results sorted by popularity (concurrent viewers when known, then total views, then original YouTube search rank). Lifetime `view_count` never satisfies the 500-live-viewer threshold. Capture up to ten feeds concurrently (five NSE + five MT5); time-slice visual/audio AI through shared single-flight model lanes and dynamically reduce new admissions under CPU/RAM pressure. Check the exact active video every 60 seconds; stop only when metadata confirms the video ended. Treat network failures as UNKNOWN. Allow manual per-feed Stop and suppress the stopped video from immediate restart. Auto-follow/reconnect subsequent broadcasts after a new live ID appears.

## Dashboard

Keep the UI clear and responsive. Present detected livestreams with channel/title/market/current live state, individual Start/Stop, mode/broker, AI/model/audio/video freshness and current content-state. Show the latest visual evidence, detected layout, cited entry/SL/TP/direction fields, transcript and audio-video sync. Consolidate the journal to show every trade with originating YouTube channel/session, broker, market/symbol/contract, mode, entry, SL, target, order IDs/ticket, accepted/partial/filled/rejected/unknown status, quantities, trailing-SL history, partial/full exit history, recovery state and P&L. Expose a prominent emergency halt and clear recovery state; do not create a per-trade manual-approval queue.

## Windows 10 build 14393 resource design

Use local CPU `llama.cpp`, Qwen3-VL 2B Q4, Q8 projector, Faster-Whisper base int8, up to ten capture workers (five NSE + five MT5), and one shared single-flight visual-inference lane plus one shared speech lane. Ingest only verified 480p–720p video; sample at low FPS, decode keyframes for preview, bound frame/audio/task queues, stagger AI review slots, and reduce new admissions under measured CPU/RAM pressure. Do not install Ollama or require Windows Update/WinGet. Detect Python 3.11/3.12 directly. Installer must install dependencies, resume model downloads, force a fresh model download automatically after integrity failure, and log diagnostics. Preserve `.env`, SQLite trade DB, channel settings and private bridge secrets before replacing the checkout. Overlay the exact tested source snapshot; do not chain brittle source patchers. Run the full source suite only after installing the backend virtualenv dependencies. Use `git add -A` under a strict `.gitignore` that excludes all keys, secrets, `.env`, databases, logs, local model files and build caches.

The 24/7 watchdog runs only while the Windows PC is powered on, awake, signed in and connected. Explain this honestly; no software can work through power loss, sleep or internet loss.

## Acceptance tests

Test frame collection/order/staleness, layout adaptation, exact observed-value citations, broadcast identity, ad/unknown guard, audio/video contradictions, Hindi/English/Hinglish command extraction, spreadsheet current-row gate, duplicate entry/exit, entry partial fill, lost response and order-tag recovery, protective-stop verification/recreation, stop partial fill, cancellation confirmation, residual protection, partial/full exits, trailing, restart recovery, MT5 account/server/symbol/ticket validation, retcode/fill reconciliation, automatic lifecycle actions and dashboard journal. Test YouTube query cadence, currently-live checks, end detection, manual stop suppression, reconnect and per-feed isolation. Run Python compilation, all unit tests, JS syntax checks and ZIP integrity.

## Truthful release reporting

Never claim live broker fill, Windows build-14393 install, MetaEditor compilation, APK binary build, long-duration stress test, performance benchmark or GitHub push unless that exact action succeeded. Unit tests with fake adapters prove software state-machine logic, not broker/exchange acceptance. The current validation environment cannot submit actual orders to the user's broker accounts or compile MQL5; call that out in release notes. Keep emergency halt, risk/quote/spread checks and `CRITICAL_RECOVERY` gating active even though trade-by-trade manual approval is removed.


## Confirmed execution sound alerts

- The dashboard must provide different audible tones for DEMO and REAL execution modes.
- Play only after a simulated fill or broker/MT5 terminal-confirmed filled quantity; never on submit/acceptance alone.
- Cover entry fills, partial exits, full exits, protective-stop fills and emergency exits.
- Store idempotent alert events with mode, broker, originating livestream/channel, symbol, quantity, fill price and order/position reference where available.
- Use local/offline audio; the dashboard must expose a mute toggle and clearly report browser audio-unlock state. Do not claim sound will play when the dashboard/browser is closed or autoplay is blocked.


### Windows PowerShell 5.1 native stderr handling (regression requirement)
Never invoke Python model downloaders or verbose unittest commands through a PowerShell native pipeline when `$ErrorActionPreference = Stop`. Use `Start-Process` with separate stdout/stderr redirection, inspect the native process ExitCode, persist both streams, and only fail on a nonzero ExitCode. Include a regression test preventing direct `& python ... 2>&1` use for long-running verbose commands.
