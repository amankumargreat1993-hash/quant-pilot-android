# Multi-stream analysis and IC Markets MT5 execution

## Livestream discovery and lifecycle

The scheduler polls the four built-in YouTube search expressions and the custom query every 15 minutes. It resolves current public livestream URLs, adds newly detected broadcasts, checks current live state every 60 seconds, marks ended streams and reconnects a saved channel to its next public live broadcast. Each detected stream is independently Start/Stop controllable. The low-resource Windows build defaults to up to 10 capture feeds (5 NSE + 5 MT5), subject to CPU/RAM admission sharing one Qwen and one Whisper model lane; it automatically downshifts to one under resource pressure.

## Video-first, layout-aware signal extraction

Presenters do not all use the same visual layout. The reviewer classifies TradingView-style charts, MT5 charts, annotated red/green zones, split chart panels, order tables, Excel/trade-log sheets, presenter overlays, mixed layouts and unknown layouts. It compares up to four recent time-ordered frames, treats the newest frame as authoritative, and retains only a per-channel layout profile—not old entry/SL/TP prices.

The visual result must cite a specific frame and the literal observed value for each required field. The backend compares cited values with extracted values and rejects missing, stale, contradictory, ambiguous or mismatched values. A visible Excel/trade-log can support a decision only when its symbol, timing and position state agree with the current chart.

Hindi/English/Hinglish audio is transcribed independently. Presenter entry/modify-SL/modify-target/partial-exit/full-exit instructions are checked against the exact same YouTube broadcast ID, current visual trade state and the unique open position/order/ticket. Audio cannot silently invent a missing visual entry or price. Audio/video disagreement means WAIT.

Ad or non-market content is classified as interruption/WAIT; no trade decisions are generated until current market-chart content returns. The supported YouTube player APIs do not expose a reliable ad-skip command, so QUANT PILOT does not automatically click/bypass Skip controls.

## NSE: Zerodha and Angel One

DEMO mode uses the local persistent paper ledger and automatic stop/target/trailing/partial/full exit management. LIVE mode uses Kite Connect or Angel One SmartAPI adapter. Entry submission is followed by order-book reconciliation; only confirmed filled quantity is protected. Partial entry remainders are cancelled/reconciled; protective SL is checked and restored when rejected/cancelled. Exit intent is persisted before protection cancellation; stable tags prevent duplicate submission after a timeout/restart. Residual positions are re-protected after partial exits. Uncertain cancellation or position state becomes visible `CRITICAL_RECOVERY` and blocks new entries.

## IC Markets MT5

The Windows EA must be compiled in MetaEditor, attached to each exact IC Markets Market Watch symbol intended for trading, and allowed to WebRequest the backend base URL. It reports account mode/server, symbol metadata, trade-server retcodes and position tickets. Backend queueing is automatic; no per-trade manual approval is required. The EA checks that the terminal's DEMO/REAL mode matches the dashboard, uses symbol tick/volume/stop metadata, places entry with initial SL/TP, verifies protection, tracks accepted asynchronous orders, and manages the exact position ticket for presenter actions, trailing SL, partial exit and full exit. The MT5 Trade/Journal and QUANT PILOT journal must be checked for actual broker results.

## Operational caveats

This source includes unit/fake-adapter tests for order states, but this environment cannot compile MQL5 with MetaEditor, log into the user's actual broker terminals, or verify real order acceptance/fills. Broker API permissions, static IP registration, account mode, margin, allowed symbols, market sessions and exchange rules must be configured by the account holder. Never treat `READY`, `QUEUED`, `PLACED` or an HTTP success as a fill. Check confirmed order history/ticket and active protection.
