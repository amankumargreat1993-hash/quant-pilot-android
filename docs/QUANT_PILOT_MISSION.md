# QUANT PILOT — current mission

The canonical current product specification is `MASTER_PROJECT_PROMPT.md` at the repository root. This file replaces legacy V5.7.0 Demo-only acceptance wording.

## Product behaviour

- Windows 10 14393 x64 local AI host, up to ten capture feeds total (five NSE + five MT5) with a shared Qwen/Whisper inference lane and adaptive CPU/RAM admission. Reviews are staggered; ten simultaneous real-time AI analyses are not claimed. Require verified 480p+ source video.
- Four preset YouTube live searches plus a custom query, discovered every 15 minutes; exact active-broadcast status checked every 60 seconds.
- Per-stream Start/Stop controls, clear live/ended/unknown states, automatic channel rebinding to a new public broadcast.
- Layout-aware recent-frame visual-first extraction with literal evidence for each signal field, independently transcribed same-broadcast audio corroboration, and current spreadsheet/order-log support only when it agrees with the active chart.
- Automatic DEMO and LIVE routing without per-trade manual approval for Zerodha, Angel One and IC Markets MT5.
- Entry, initial protective stop, broker fill/partial-fill reconciliation, trailing SL, partial/full exits, duplicate prevention, restart recovery and exact MT5 ticket handling.
- Unified dashboard and complete trade journal with originating channel/session, evidence, broker/order/ticket, fill state, lifecycle events and P&L.

## Execution integrity

No code path may treat order submission as a fill. Each adapter reconciles the broker's order book/trade state; the MT5 EA checks terminal trade-server retcodes and actual positions. Unique tags and persisted action intents prevent a timeout from becoming a duplicate trade. Partial fills must be protected at the exact confirmed quantity. A failed or ambiguous cancellation, exit or stop enters `CRITICAL_RECOVERY`; new entries are paused until exposure is reconciled.

The Dashboard has a global emergency halt. It is not a per-trade approval queue. The global mode and selected broker must match the intended broker account/terminal.

## Validation and release

The unit suite uses fake broker adapters and fixture frames/audio. It is not a real-broker fill certification. The MQL5 EA must be compiled in MetaEditor, and the final package must be installed on the target Windows PC. Do not claim these external acceptance steps until completed.
