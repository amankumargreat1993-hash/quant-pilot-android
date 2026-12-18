# QUANT PILOT — RELEASE VALIDATION REPORT

**Release target:** Windows 10 x64 build 14393 · Intel Core i3-7100 · 8 GB RAM · Owner: Aman Kumar

## Build-container checks

- Python unit tests: **275 passed**.
- Python compilation: **passed** (`backend/*.py`, `tests/*.py`).
- Browser JavaScript syntax: **passed** (`backend/static/*.js`).
- Source contract validation: **passed** (`scripts/validate_source.sh`).
- The regression suite includes YouTube popularity threshold/fallback rules, 10-feed ceiling with 5-per-market quota, versioned settings migration, minimum 480p resolution selection, shared inference scheduling, broker lifecycle state transitions and Windows installer handling.

## Current implementation

- 50 saved channel definitions; hard software ceiling of 10 capture feeds total, maximum five NSE_OPTIONS and five MT5. Live RAM/CPU admission can reduce new starts.
- YouTube search runs four configured queries plus an optional custom query every 15 minutes. It inspects up to 30 search entries, returns up to five qualifying public current-live streams with at least 500 **concurrent** viewers, and ranks by live viewers. Only when no current-live result reaches 500 does it fall back to the five most popular current-live results, ordered by current viewers when available, lifetime views, then YouTube search rank. Lifetime views are never counted as live viewers.
- Exact active-video live state is rechecked every 60 seconds; unknown network/metadata states do not prove that a stream ended.
- Stream ingest requires a verified 480p–720p video track and refuses below-480p or unknown-resolution streams. Keyframe sampling and bounded queues reduce work.
- All capture sessions share a single-flight local Qwen visual lane and Faster-Whisper speech lane. AI reviews are staggered and adapt to model latency/host pressure. Ten simultaneous real-time AI analysts are **not** claimed on the i3/8 GB PC.
- Video/chart evidence is primary; Hindi/English/Hinglish audio and visible trade logs are independent cross-checks. Stale, ambiguous, unrelated or contradictory evidence fails closed.
- The code includes automatic DEMO/LIVE routing paths for Zerodha, Angel One and IC Markets MT5, with broker/order-state reconciliation, protective-stop, partial/full exit and trailing logic. The test suite uses fake broker/terminal adapters and fixture data.
- The dashboard includes per-feed Start/Stop, auto-discovery status, trade journal and confirmed-fill DEMO/REAL sounds. Android remote-monitor source and an APK workflow are included; a compiled APK is not included.

## Not verified in this build environment

- Installation/execution on the user's Windows 10 build 14393 machine or a sustained 10-feed performance/latency benchmark. The 10 is a hard software ceiling, not a guarantee that the PC's available RAM/CPU will admit ten simultaneous workers.
- MetaEditor compilation or runtime behavior of the MQL5 EA on an IC Markets terminal.
- Login, order acceptance, fills, protective orders or position modifications on the user's real Zerodha, Angel One or IC Markets accounts. Unit tests do not prove broker acceptance or profitability.
- A prebuilt Android APK binary.
- GitHub push of this exact release snapshot.

Before unattended or REAL operation, install on the target PC, verify local model throughput and memory headroom, compile/attach the MT5 EA, and test each broker in DEMO. Confirm fills and protective orders in the broker/terminal itself. The watchdog runs only while Windows remains powered, awake, signed in and online.
