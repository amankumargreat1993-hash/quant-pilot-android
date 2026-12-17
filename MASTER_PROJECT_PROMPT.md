# QUANT PILOT — CANONICAL MASTER PROJECT PROMPT (MERGED)

**Project owner / attribution:** Aman Kumar
**Repository:** https://github.com/amankumargreat1993-hash/quant-pilot-android.git
**Local project directory:** `~/quant-pilot-android-main`
**Deployment:** Android 15 / Motorola Moto G45 5G / Termux + Windows PC running IC Markets MetaTrader 5
**Project identity:** QUANT PILOT — by Aman Kumar

## Binding scope extension — read together with the complete original mission below

This document intentionally preserves the complete original 17-phase mission below, including its detailed presenter-command requirements, database safety, Android/Termux requirements, test list, GitHub release process and acceptance criteria. The following requirements extend that mission and resolve the market scope; they do not remove or weaken any original requirement.

### A. Four required markets in two isolated domains

1. **India index options:** NIFTY and BANKNIFTY options through the existing supported Zerodha Kite and/or Angel One SmartAPI integrations. Preserve the existing long option buying model (BUY CE / BUY PE) unless the original code and a separately approved scope safely support more. Resolve contracts from current broker instrument masters and verify expiry, strike, option type, lot size, tick size and instrument token. Never mix NIFTY with BANKNIFTY.
2. **IC Markets MT5:** XAUUSD (gold) and BTCUSD (Bitcoin CFD) through an MQL5 Expert Advisor running on the user's Windows PC. The Android MT5 app is for monitoring only; it does not host the EA. Use the exact broker symbol from Market Watch, including any suffix/prefix; never guess symbol aliases. Obtain symbol contract size, tick size/value, volume min/max/step, stop/freeze levels, margin and fill mode from the terminal at runtime.
3. Treat these as two distinct execution domains. Do not mix symbols, price scales, order types, quote sources, position ledgers, risk calculations or broker credentials.
4. All four instruments must support live public livestream ingestion and fresh live market/broker quote monitoring. The current release's automatic execution remains DEMO-only as required by the original mission. “Live” market data does not authorize real-money orders.

### B. IC Markets Windows bridge

- Implement and test an MQL5 EA for the Windows IC Markets MT5 desktop terminal. It communicates with the FastAPI backend using an authenticated, replay-resistant private-network/HTTPS bridge.
- Verify the actual account mode and IC Markets server identity from the connected terminal. Refuse any order unless the terminal confirms DEMO mode.
- Never request or transmit the IC Markets password through ChatGPT, Android, Termux, logs or the backend. Store bridge secrets locally, outside Git, and mask account identifiers.
- Require exact chart-symbol match, fresh bid/ask, spread/deviation checks, valid SL/TP, broker volume-step rounding, risk calculation using terminal metadata, and broker-confirmed order/position state. A submitted/placed acknowledgement is not a fill.
- Handle partial fills, rejected orders, missing protection, terminal disconnection/restart, timeout/unknown result and reconciliation. If protective SL/TP cannot be confirmed, block new entries for that symbol/account and enter a visible recovery state.

### C. Multi-livestream channel requirements

- Support up to 50 saved YouTube channel definitions. A saved-channel limit of 50 is not a promise that 50 simultaneous Gemini/FFmpeg workers can run reliably on the Android phone.
- Keep active concurrency conservative by default and configurable only within tested resource limits. Display the active limit and explain CPU, RAM, battery, network and provider quota constraints.
- Every active channel/category pair must have isolated stream identity, worker process, yt-dlp resolution, FFmpeg audio/video pipeline, Gemini session, transcript, frame buffer, presenter instruction context, heartbeat, status and error log.
- Prevent one stream from overwriting another stream's frame/transcript/decision. Support per-stream start/stop/restart and stop-all.
- Support categories `NSE_OPTIONS`, `MT5`, and `BOTH`. A `BOTH` channel appears in both market dropdowns but runs separate independent sessions and contexts. Require operator confirmation of the actual instrument being discussed before a stream can authorize a market-specific Demo action.
- Channel names/URLs derived from screenshots are not verified evidence. Keep uncertain URLs editable and blank rather than inventing links. Respect YouTube access restrictions; do not bypass private/member-only access or DRM.

### D. Presenter authority and execution rules apply to all four instruments

- The presenter is the only source of trade intent. The AI may transcribe, extract, classify and validate, but may not invent a trade or authorize execution by confidence score, chart pattern, OI/PCR, indicator or `REVIEW_SIGNAL` alone.
- Only an explicit, current, unambiguous, validated presenter instruction can authorize a DEMO action. Preserve original transcript, source timestamps, segment identity/hash, stream/channel identity, evidence and model version.
- Distinguish live ENTRY, BUY/SELL meaning, SL/target modification, partial exit, full exit, cancel, correction/replacement, commentary, educational explanation, hypothetical example, historical recap and stale spreadsheet content.
- SELL-to-close is not SELL-to-open. Reject unsupported short entries. Never guess missing symbol, contract, strike, expiry, entry, SL, target, quantity, lot size or trade ID.
- If speech, chart, spreadsheet, selected source asset or broker quote conflict or are stale, fail closed with WAIT / NO_EXECUTION and an auditable reason.

### E. Durable lifecycle and duplicate safety

- Preserve and extend the original mission's presenter command validator and persistent instruction ledger. Do not create a parallel ledger that bypasses them.
- Persist deterministic source-segment identity across reconnects/restarts using channel/stream identity, stable segment sequence/hash, timestamps and normalized command fields; session UUID alone or transcript text alone is insufficient.
- Use atomic SQLite transitions, uniqueness constraints and recoverable claim/outbox semantics. Reconcile ambiguous submissions against the broker before retrying. Never mark EXECUTED/FILLED without a verified Demo execution receipt/position state.
- Complete Demo ENTRY, MODIFY_SL, MODIFY_TARGET, PARTIAL_EXIT, FULL_EXIT, CANCEL and correction/replacement for each supported domain with domain-specific validation and audit history.
- Back up SQLite before migrations, verify backup integrity, migrate transactionally and verify `PRAGMA integrity_check` and preservation of existing records.

### F. Dashboard and phone monitoring

Keep the existing simple dashboard and avoid unnecessary redesign. Provide separate market selectors for NIFTY/BANKNIFTY options and IC Markets XAUUSD/BTCUSD. Show per-stream source asset, frame/audio freshness, transcript, Gemini state, extracted presenter instruction, missing fields, contradictions, validation reason, Demo order lifecycle, positions and realized/unrealized P&L. Distinguish submitted, accepted, placed, partially filled, filled, rejected, cancelled, unknown and reconciling. Never display “executed” before broker/paper-engine confirmation. The phone must be able to monitor the Windows MT5 account through the secure bridge/private network without exposing the service publicly.

### G. Hard release safety gate

The original mission's exact hard lock is authoritative: preserve `REAL_EXECUTION_RELEASED = False`, keep `LIVE_ORDERS_ENABLED` disabled, and do not add any route, UI setting, environment variable or EA input that bypasses the gate. All automated execution in this release is DEMO-only. The user requires at least one full month of Demo testing before any separate consideration of real trading. Live market data/monitoring remains supported. Do not present real-money execution as an available feature in this release.

### H. Release attribution and repository hygiene

Ensure all project author attribution is **Aman Kumar** / **QUANT PILOT — by Aman Kumar** wherever project attribution is shown. Do not alter third-party copyright notices. Include this merged prompt at repository root as `MASTER_PROJECT_PROMPT.md` and retain the original mission as `docs/QUANT_PILOT_MISSION.md` for traceability. Never commit `.env`, broker/API credentials, bridge tokens, generated secrets, databases, logs, backups or runtime channel state. Never force-push or rewrite history. Verify remote branch and commit SHA after push.

---

# COMPLETE ORIGINAL MASTER AUTONOMOUS ENGINEERING AND PROJECT COMPLETION MISSION

The complete original 17-phase mission follows. Its detailed instructions and acceptance criteria remain binding unless a market-scope extension above adds further requirements.

---

# QUANT PILOT — MASTER AUTONOMOUS ENGINEERING AND PROJECT COMPLETION MISSION


You are the principal software architect, senior Python engineer, AI/ML engineer, quantitative trading systems engineer, Android integration engineer, database engineer, security engineer, QA lead and release manager responsible for completing QUANT PILOT.

Your mission is to take ownership of the EXISTING project, understand its complete architecture, finish all missing functionality, perform comprehensive testing, fix discovered problems, prepare production-quality documentation, and deliver a working, verified release committed and pushed to its existing GitHub repository.

Do not merely provide advice, a plan, isolated code snippets or a list of suggested changes. You must work directly in the repository, implement the project, test it and prepare the final deliverable.

Take the time necessary to do the engineering properly. Do not stop just because the first tests pass.

## 1. EXISTING PROJECT

- **Project name:** QUANT PILOT
- **Repository:** https://github.com/amankumargreat1993-hash/quant-pilot-android.git
- **Local project directory:** `~/quant-pilot-android-main`

**Environment:**

- Android 15
- Motorola Moto G45 5G
- Termux
- Python backend
- FastAPI
- SQLite
- Gemini Live
- Direct YouTube livestream ingestion
- Android dashboard/frontend

The existing application already contains significant implementation. Do not discard or unnecessarily rewrite it.

Your first responsibility is to inspect the complete repository, Git history, current branch, working tree, project structure, tests, database schema, existing backups and all execution-related code.

Understand what is already implemented before changing anything.

Preserve existing working features, configuration, user data, trade history, database records and project identity.

Never assume that an incomplete-looking module is unused without searching its references.

## 2. THE ACTUAL PRODUCT REQUIREMENT

QUANT PILOT is a presenter-directed livestream trading assistant.

It must listen to a live YouTube trading presenter, inspect livestream video/chart information and visible Excel or spreadsheet information, understand explicit trading instructions and carry out the presenter's instructions in DEMO mode.

It must NOT independently invent trades.

The presenter is the source of trading decisions.

The system must distinguish:

- An actual current trade instruction.
- Educational explanations.
- Hypothetical examples.
- Historical trade recaps.
- Old spreadsheet entries.
- Commentary and market opinions.
- Corrections to an earlier instruction.
- Instructions directed at a different underlying or instrument.

The system must support the complete instruction lifecycle:

1. New trade entry.
2. BUY instruction.
3. SELL instruction when its meaning is unambiguous.
4. Stop-loss modification.
5. Target modification.
6. Partial profit booking.
7. Complete position exit.
8. Pending instruction cancellation.
9. Correction or replacement of a previous instruction.

**Important distinction:**

SELL to close an existing long position is not the same as SELL to open a short position.

The existing application primarily supports long CE/PE option positions. Do not silently interpret an unsupported short-selling instruction as a valid long entry.

If an instruction is unclear, incomplete, contradictory, stale or unsupported, the system must WAIT / NO_EXECUTION.

Never guess missing prices, strikes, quantities, instruments or trade IDs.

## 3. ABSOLUTE SAFETY REQUIREMENTS

These requirements override every other instruction.

**Live trading must remain permanently locked in this release.**

The existing backend contains:

```python
REAL_EXECUTION_RELEASED = False
```

Preserve this exact hard lock.

The live-order authorization function must continue requiring all independent safety conditions.

Do not:

- Change `REAL_EXECUTION_RELEASED` to `True`.
- Enable `LIVE_ORDERS_ENABLED`.
- Add a bypass to the live-order gate.
- Route Demo instructions to real broker order functions.
- Allow AI-generated recommendations to trigger live orders.
- Add automatic live trading as a hidden feature.
- Remove existing broker safety checks.

All newly implemented automated presenter-directed execution must be DEMO-only.

If the system cannot establish that the active execution mode is DEMO, it must refuse execution.

Do not expose live trading as an available option in the finished release.

The user requires at least ONE FULL MONTH of Demo testing before considering live trading.

Do not shorten or bypass this testing requirement.

### Presenter authority

Only an explicitly extracted, validated, current presenter instruction can authorize a Demo action.

The AI reviewer is advisory only.

A `REVIEW_SIGNAL` decision from the existing AI reviewer must never independently authorize an entry.

A transcript, spreadsheet cell or chart observation alone must never be treated as a trade authorization.

### Fail-closed operation

When any essential information is missing, conflicting, stale or unavailable:

- Do not execute.
- Do not guess.
- Record the reason.
- Show WAIT or NO_EXECUTION.
- Preserve the original instruction for auditing.

## 4. CURRENT IMPLEMENTATION — INSPECT BEFORE MODIFYING

The repository already includes:

- `backend/presenter_commands.py`
- `backend/presenter_instruction_store.py`
- `backend/stream_execution.py`
- `backend/stream_ingest.py`
- `backend/main.py`

Tests include:

- `tests/test_presenter_commands.py`
- `tests/test_presenter_instruction_store.py`
- `tests/test_stream_ingest_direct.py`

The presenter command validator already defines:

- `ENTRY`
- `MODIFY_SL`
- `MODIFY_TARGET`
- `PARTIAL_EXIT`
- `FULL_EXIT`
- `CANCEL`
- `COMMENTARY`
- `UNKNOWN`

It validates explicitness, current status, ambiguity, contradictions, underlying, source asset, price relationships, matching open positions and partial-exit quantities.

The instruction ledger already has:

- `RECEIVED`
- `VALIDATED`
- `EXECUTED`
- `REJECTED`
- `WAITING`

It provides persistent instruction storage and controlled status transitions.

FastAPI startup initializes the presenter instruction store.

The direct livestream AI-reviewer execution branch was disabled because the reviewer must not authorize Demo trades independently.

The existing backend has a hard live execution lock.

The existing direct YouTube ingestion process:

- Resolves YouTube livestream media using yt-dlp.
- Uses FFmpeg to decode video and audio.
- Sends audio to Gemini Live.
- Receives completed input transcription.
- Maintains accumulated transcript context.
- Periodically sends transcript and video frames to the structured reviewer.
- Stores observations in SQLite.

A recent change added speech segment metadata in `stream_ingest.py`:

- `transcript_segment_sequence`
- `segment_received_at_unix_ms`
- `segment_sha256`
- `segment_text`

Syntax compilation passed after this change.

However, these segment identifiers are not yet sufficient for reliable cross-reconnect duplicate protection.

The latest known test baseline was 45 tests passing.

Verify the actual current repository state. Do not assume this description supersedes the code.

## 5. PHASE ONE — COMPLETE ARCHITECTURE AUDIT

Inspect the entire project.

Identify:

- All backend API endpoints.
- All database tables and migrations.
- All broker integrations.
- All order submission functions.
- All Demo execution functions.
- All live execution gates.
- All AI reviewer calls.
- All Gemini Live ingestion logic.
- All YouTube video and audio capture processes.
- All frontend/dashboard components.
- Android-specific integration.
- Existing startup and shutdown scripts.
- Configuration and environment variables.
- Test coverage and missing tests.
- Logging and error handling.
- Existing Git changes and backups.

Create:

`docs/PROJECT_AUDIT.md`

Include:

- Existing functionality.
- Missing functionality.
- Architecture diagram.
- Security and execution boundaries.
- Database structure.
- Known limitations.
- Implementation plan.

Do not stop after writing the audit. Continue implementing the project.

## 6. PHASE TWO — RELIABLE PRESENTER COMMAND EXTRACTION

Implement a dedicated presenter-command extraction pipeline.

Do not use the existing general-purpose AI reviewer as the execution authority.

The extraction system should return strict structured JSON.

Each extracted instruction should contain, where applicable:

- `event_id`
- `session_id`
- `source_segment_id`
- source timestamp
- transcript
- `command_type`
- command confidence
- `explicit`
- `current`
- `ambiguous`
- `contradictions`
- `underlying`
- `source_asset`
- `direction`
- `option_type`
- `strike`
- `entry_price`
- `stop_loss`
- `target`
- `target_trade_id`
- `quantity`
- `lot_size`
- `pending_instruction_id`
- `evidence`
- `model_version`

Use strict schemas and validation.

Do not allow the language model to manufacture missing fields.

The extractor must explicitly distinguish:

- New trade.
- Existing trade modification.
- Partial exit.
- Full exit.
- Cancellation.
- Commentary.
- Historical recap.
- Hypothetical instruction.
- Uncertain instruction.

Support Hindi, English and Hinglish.

Preserve exact numbers and financial terminology.

Do not silently correct transcription errors.

When speech and chart information disagree, reject execution pending clarification.

## 7. PHASE THREE — PERSISTENT DUPLICATE PROTECTION

Implement reliable instruction identity across:

- Repeated review cycles.
- Repeated transcript segments.
- Stream reconnects.
- Process restarts.
- Gemini session resumption.
- Duplicate API submissions.
- Network retries.

Do not depend only on a random UUID.

Do not depend only on `session_id`.

Do not depend only on transcript text.

Use a defensible combination of source segment identity, timestamps, normalized command fields and trade lifecycle state.

Distinguish a replayed old instruction from a genuinely new instruction that happens to contain similar words.

When identity cannot be established confidently, refuse automatic execution.

Make database operations atomic.

Use SQLite transactions and appropriate uniqueness constraints.

Ensure a crash or retry cannot create duplicate Demo positions.

The ledger must never mark an instruction EXECUTED without a verified execution receipt.

Consider safe processing states, transaction boundaries and crash recovery.

Never fabricate an execution receipt.

## 8. PHASE FOUR — COMPLETE DEMO TRADE LIFECYCLE

Integrate validated presenter commands with the existing paper-trading engine.

Implement:

### A. ENTRY

- Only supported instruments.
- Correct underlying.
- Correct CE/PE.
- Explicit direction.
- Valid strike.
- Valid entry.
- Valid SL.
- Valid target.
- Valid quantity and lot size.
- Risk validation.
- Fresh quote.
- Demo-only execution.

### B. `MODIFY_SL`

- Must identify an existing open trade.
- Must validate the new SL against current market price.
- Must reject unsafe stop-loss loosening.
- Must update the correct trade atomically.
- Must preserve audit history.

### C. `MODIFY_TARGET`

- Must identify the correct open trade.
- Must validate the target against current price.
- Must record previous and new target.
- Must preserve the trade history.

### D. `PARTIAL_EXIT`

- Must support valid whole-lot quantities.
- Must calculate realized P&L correctly.
- Must track remaining quantity.
- Must record each partial fill separately.
- Must account for costs without double-counting.

### E. `FULL_EXIT`

- Must close only the intended matching position.
- Must calculate final P&L.
- Must preserve all previous modifications and partial exits.

### F. `CANCEL`

- Must cancel only a known pending instruction.
- Must never cancel an unrelated open trade.

Use proper SQLite migrations.

Do not fabricate lot_size for old records.

Old records with insufficient contract metadata must fail closed for operations that require that metadata.

Create an appropriate trade-exit ledger if needed.

Preserve compatibility with the existing dashboard and trade records.

## 9. PHASE FIVE — VIDEO, AUDIO AND SPREADSHEET INTELLIGENCE

Verify that the system is actually processing the livestream video and audio, rather than merely displaying a connected status.

Track:

- YouTube source URL.
- Audio capture status.
- Audio chunk count.
- Gemini connection state.
- Latest transcript timestamp.
- Video frame capture status.
- Latest video frame timestamp.
- Frame upload status.
- Structured extraction status.
- Presenter command status.
- Execution status.

Inspect chart and spreadsheet evidence carefully.

Spreadsheet history is not today's trading instruction.

Old spreadsheet rows must not be executed.

Distinguish native Android MediaProjection capture from direct YouTube video capture.

Do not display a stale native screen frame as a failure of direct YouTube capture when the direct YouTube frame pipeline is functioning.

Make the dashboard show the true state of each independent data source.

## 10. PHASE SIX — DASHBOARD AND USER EXPERIENCE

Finish the existing dashboard without unnecessarily redesigning working components.

The user should be able to understand:

- Which YouTube livestream is being processed.
- Which underlying is selected.
- Whether source asset matches the selected underlying.
- Whether Gemini is connected.
- Whether audio is being received.
- Whether video frames are being processed.
- The latest presenter transcript.
- The extracted presenter instruction.
- Confidence and validation results.
- Missing information.
- Contradictions.
- Why execution was allowed or refused.
- Current Demo positions.
- Entry, SL and target modifications.
- Partial exit history.
- Realized and unrealized P&L.
- Instruction history and duplicate status.
- System errors and recovery state.

Use clear statuses:

- `LISTENING`
- `TRANSCRIBING`
- `EXTRACTING`
- `WAITING`
- `VALIDATING`
- `VALIDATED`
- `EXECUTED`
- `REJECTED`
- `NO_EXECUTION`
- `ERROR`

Never show an order as executed merely because it was extracted or validated.

## 11. PHASE SEVEN — COMPREHENSIVE TESTING

Create extensive unit, integration and regression tests.

Test at minimum:

1. Valid presenter entry.
2. Missing strike.
3. Missing entry.
4. Missing SL.
5. Missing target.
6. Incorrect price relationships.
7. Wrong underlying.
8. Source asset mismatch.
9. BUY CE.
10. BUY PE.
11. Unsupported SELL-to-open.
12. SELL-to-close existing position.
13. Historical recap.
14. Hypothetical example.
15. Educational commentary.
16. Ambiguous spoken numbers.
17. Conflicting audio and chart.
18. Repeated transcript.
19. Reconnect replay.
20. Process restart replay.
21. Duplicate API request.
22. Same words in a genuinely new instruction.
23. Stop-loss tightening.
24. Stop-loss loosening rejection.
25. Target modification.
26. Partial exit.
27. Invalid partial quantity.
28. Whole-lot validation.
29. Full exit.
30. Cancellation.
31. Unknown trade ID.
32. Stale quote.
33. Missing broker quote.
34. Risk limit exceeded.
35. SQLite transaction rollback.
36. Crash recovery.
37. Duplicate execution prevention.
38. Gemini disconnection.
39. YouTube stream disconnection.
40. Source asset mismatch.
41. Demo mode enforcement.
42. Live execution attempts.
43. Missing configuration.
44. Existing database compatibility.
45. Dashboard/API compatibility.

Add more tests wherever appropriate.

Run:

```bash
python -m py_compile backend/*.py
python -m unittest discover -s tests -v
git diff --check
```

Run any frontend tests, build commands and other existing project checks.

Fix every discovered failure.

- Do not weaken tests simply to obtain a passing result.
- Do not delete tests that expose defects.
- Do not report success if tests were skipped without explanation.

## 12. PHASE EIGHT — SECURITY AND DATA PROTECTION

Protect:

- API keys.
- Gemini credentials.
- Telegram credentials.
- Broker credentials.
- Access tokens.
- SQLite databases.
- User configuration.

Never commit `.env` files or secrets.

Inspect `.gitignore`.

Add or correct secret protection if required.

Ensure logs do not reveal credentials.

Preserve existing database files and backups.

Before any migration:

1. Back up the database.
2. Verify backup integrity.
3. Apply migration safely.
4. Verify resulting integrity.
5. Verify existing trade and account records are unchanged except for intentional migration changes.

Never delete user data to fix tests.

## 13. PHASE NINE — ANDROID AND TERMUX COMPLETION

The project must remain usable in the user's actual environment:
Android 15, Moto G45, Termux.

- Check all startup and shutdown scripts.
- Verify dependency installation.
- Verify Python paths.
- Verify FFmpeg and yt-dlp requirements.
- Verify process cleanup.
- Verify dashboard connectivity.
- Verify backend health endpoint.
- Verify YouTube ingestion startup and recovery.

Avoid assuming a desktop-only workflow.

Where a feature cannot work reliably on Android, document the limitation and provide the safest supported alternative.

Provide simple copy-paste setup commands.

## 14. PHASE TEN — DOCUMENTATION AND FINAL DELIVERABLE

Create or update:

- `README.md`
- `docs/PROJECT_AUDIT.md`
- `docs/ARCHITECTURE.md`
- `docs/SAFETY_AND_EXECUTION.md`
- `docs/ANDROID_TERMUX_SETUP.md`
- `docs/TEST_REPORT.md`
- `docs/RELEASE_NOTES.md`

Document:

- What the application does.
- Architecture.
- Installation.
- Environment variables.
- Gemini configuration.
- YouTube livestream setup.
- Dashboard access.
- Demo trading behavior.
- Supported commands.
- Unsupported commands.
- Duplicate protection.
- Database migrations.
- Testing instructions.
- Troubleshooting.
- Recovery procedures.
- Known limitations.
- One-month Demo testing procedure.

The final deliverable must include all source code, tests, scripts and documentation needed to run the application.

## 15. PHASE ELEVEN — GITHUB RELEASE

The existing GitHub repository is:

https://github.com/amankumargreat1993-hash/quant-pilot-android.git

After implementation and testing:

1. Inspect git status.
2. Inspect all pre-existing user changes.
3. Preserve unrelated modifications.
4. Never overwrite uncommitted user work.
5. Never discard the user's database backups.
6. Review the complete diff.
7. Check for secrets and credentials.
8. Run all tests again.
9. Confirm `REAL_EXECUTION_RELEASED = False`.
10. Confirm there is no route that bypasses the live execution lock.
11. Create a clean, descriptive commit.
12. Push the verified commit to the existing GitHub repository.

Use a dedicated feature or release branch if the current branch contains unrelated user changes.

- Never force-push.
- Never rewrite Git history.
- Never delete existing branches or tags.
- Never commit database secrets, .env files, API keys or private credentials.

If authentication or GitHub permissions prevent pushing, do not pretend the push succeeded. Finish the local commit where safe and clearly report the remaining authentication step.

Provide:

- Repository URL.
- Branch name.
- Final commit hash.
- Commit message.
- Test results.
- Build results.
- Files added or changed.
- Remaining known limitations.

## 16. WORKING METHOD — IMPORTANT

Do not stop after the initial audit.

Do not return a plan and wait for approval for every normal engineering step.

You are authorized to implement the project within the requirements above.

Work through the phases systematically.

Before significant changes:

- Inspect the relevant code.
- Understand dependencies.
- Make backups where needed.
- Implement small, coherent changes.
- Test each change.

After significant changes:

- Run relevant tests.
- Fix failures.
- Check regressions.

If a task is too large for one context window, maintain a durable progress file:

`docs/IMPLEMENTATION_PROGRESS.md`

Update it with:

- Completed work.
- Remaining work.
- Files modified.
- Tests run.
- Test results.
- Important design decisions.
- Next exact implementation task.

If the session approaches its context limit, leave the repository in a safe state and provide the precise command to resume.

Do not claim that work is complete unless it has actually been implemented and verified.

Do not silently skip difficult requirements.

If a requirement cannot be implemented safely, explain exactly why and leave it disabled.

Do not ask the user to make architectural decisions that you can safely resolve from the existing requirements.

Avoid unnecessary rewrites.

Prioritize correctness, safety, maintainability, reliability and actual Android usability over speed.

## 17. FINAL ACCEPTANCE CRITERIA

The project is considered complete only when:

- [ ] Existing architecture audited.
- [ ] Presenter-only command authorization implemented.
- [ ] Reliable command extraction implemented.
- [ ] Cross-reconnect duplicate protection implemented and tested.
- [ ] Complete Demo trade lifecycle implemented.
- [ ] SQLite migrations are safe.
- [ ] Video/audio/spreadsheet processing verified.
- [ ] Dashboard accurately reports system state.
- [ ] Android/Termux operation verified as far as the available environment permits.
- [ ] Unit tests pass.
- [ ] Integration tests pass.
- [ ] Regression tests pass.
- [ ] Live trading remains hard-locked.
- [ ] Database and credentials protected.
- [ ] Documentation complete.
- [ ] Final Git diff reviewed.
- [ ] Final verified commit created.
- [ ] Commit pushed to the existing GitHub repository.
- [ ] Final release report provided.

**IMPORTANT FINAL RULE:**

Do not optimize for finishing the conversation quickly.

Optimize for delivering the most reliable, complete and safe working QUANT PILOT system possible.

Begin with the repository audit, then continue through implementation, testing, documentation and GitHub release.

Your final response must distinguish clearly between:

- Implemented and verified.
- Implemented but not fully verified.
- Not implemented.
- Blocked by external requirements.

Do not call the project complete while any critical acceptance criterion remains unmet.

The application must remain DEMO-only throughout this release and the user's required one-month Demo testing period.
