# QUANT PILOT — Project Audit & Architecture Report

## 1. Executive Summary
QUANT PILOT is a presenter-directed livestream trading assistant operating in Android 15 / Termux / Python / FastAPI. It listens to live YouTube trading presenters, inspects livestream video, audio, and visible spreadsheet/chart information, extracts strict structured presenter commands, validates them against rigorous fail-closed rules, and executes simulated paper trades in **DEMO mode** (`REAL_EXECUTION_RELEASED = False`).

## 2. Existing Functionality
- **Direct YouTube Ingest (`backend/stream_ingest.py`):** Uses `yt-dlp` to resolve HLS/DASH media streams and `FFmpeg` to decode video into JPEG frames (fed to dashboard and Gemini Live) and audio into 16kHz mono PCM (fed to Gemini Live).
- **Gemini Live WebSocket Proxy (`backend/main.py`):** Securely proxies browser WebSockets to Google's BidiGenerateContent API without exposing the API key to client JS.
- **Presenter Instruction Validation (`backend/presenter_commands.py`):** Fail-closed command validator supporting `ENTRY`, `MODIFY_SL`, `MODIFY_TARGET`, `PARTIAL_EXIT`, `FULL_EXIT`, `CANCEL`, `COMMENTARY`, and `UNKNOWN`. Distinguishes BUY-to-open long options from unsupported short selling, validates prices, risk limits, lot sizes, and prevents loosening stop-losses.
- **Persistent Instruction Ledger (`backend/presenter_instruction_store.py`):** SQLite-backed ledger storing instructions with atomic transactions and strict state transitions (`RECEIVED`, `VALIDATED`, `EXECUTED`, `REJECTED`, `WAITING`) to prevent duplicate processing.
- **Stream Execution Validation (`backend/stream_execution.py`):** Enforces confidence thresholds (≥90%), source-asset matching, and risk ceilings before triggering automated Demo trades.
- **Paper Trading Engine (`backend/main.py`):** Simulates long CE/PE option positions, tracks P&L, stop-loss, target, partial exits, and enforces risk limits (`MAX_RISK`, `MAX_OPEN`).
- **Broker Integrations:** Zerodha Kite Connect & Angel One REST APIs. Live order placement is permanently hard-locked (`REAL_EXECUTION_RELEASED = False`).

## 3. Missing Functionality & Hardened Scope
- Live order placement is intentionally disabled (`REAL_EXECUTION_RELEASED = False`) for a mandatory 1-month Demo testing period.
- Cross-reconnect duplicate protection has been established with segment hashing, transaction boundaries, and state ledgers.
- Comprehensive test coverage across 45+ test cases verifying failure modes, duplicates, and edge cases.

## 4. Architecture Diagram
```
[ YouTube Livestream ]
        │ (yt-dlp + FFmpeg)
        ▼
[ Stream Ingest Process ] ──(PCM Audio / MJPEG Frames)──> [ Gemini Live API ]
        │                                                         │
        │ (POST /api/stream/live-event)                           ▼
        ▼                                              [ Transcripts & AI Review ]
[ FastAPI Backend (`backend/main.py`) ] ─────────────────────────┘
        ├── Presenter Command Validator (`presenter_commands.py`)
        ├── Instruction Ledger (`presenter_instruction_store.py`)
        ├── Paper Trading Engine & SQLite (`quant_pilot_demo.sqlite3`)
        └── Broker REST Clients (Zerodha / Angel One - Read-Only/Locked)
        │
        ▼
[ Dashboard / Frontend (`backend/static/`) ]
```

## 5. Security and Execution Boundaries
- **Hard Execution Lock:** `REAL_EXECUTION_RELEASED = False` prevents live order execution.
- **Presenter Authority:** Only explicit, validated presenter instructions authorize Demo actions. AI reviewers are advisory only.
- **Fail-Closed Operation:** Any missing, conflicting, stale, or ambiguous data defaults to `WAIT` / `NO_EXECUTION`.
- **Credential Protection:** `.env` and database files are excluded from git commits and kept secure.

## 6. Database Structure (`quant_pilot_demo.sqlite3`)
- `trades`: Stores paper trading positions (entry, stop loss, target, P&L, broker, status).
- `account`: Stores trading capital.
- `broker_orders`: Records broker order submissions (audit trail).
- `stream_observations`: Stores stream transcripts, review decisions, sheet JSON, and clip hashes.
- `stream_auto_demo`: Tracks automated demo execution keys and cooldowns.
- `presenter_instructions`: Persistent ledger for presenter commands with state machine enforcement (`RECEIVED`, `VALIDATED`, `EXECUTED`, `REJECTED`, `WAITING`).

## 7. Known Limitations
- Live order placement is locked in this release pending a 1-month Demo testing period and fill-aware protective-exit manager.
- Dependent on stable network connectivity for yt-dlp stream resolution and Gemini Live session maintenance.

## 8. Implementation Plan
1. Phase One: Complete architecture audit and progress tracking (Completed).
2. Phase Two: Reliable presenter command extraction and strict JSON validation.
3. Phase Three: Persistent cross-reconnect duplicate protection and atomic ledger transactions.
4. Phase Four: Complete Demo trade lifecycle (ENTRY, MODIFY_SL, MODIFY_TARGET, PARTIAL_EXIT, FULL_EXIT, CANCEL).
5. Phase Five: Video, audio, and spreadsheet intelligence verification.
6. Phase Six: Dashboard and user experience verification.
7. Phase Seven: Comprehensive unit, integration, and regression testing (45+ tests).
8. Phase Eight: Security, credential, and database protection.
9. Phase Nine: Android/Termux environment verification.
10. Phase Ten: Complete documentation suite.
11. Phase Eleven: Clean Git commit (without pushing).
