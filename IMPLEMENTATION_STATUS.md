## Current release target — 10-feed capture + popularity-ranked discovery

- Hard ceiling: 10 concurrent capture workers total, limited to 5 NSE_OPTIONS and 5 MT5. Runtime CPU/RAM sampling may lower the admission ceiling; existing feeds are not silently terminated.
- One shared Qwen vision lane and one shared Faster-Whisper lane time-slice AI review. This is not ten simultaneous real-time AI agents, and target-PC performance still needs a real Windows benchmark.
- YouTube search examines up to 30 results per query, keeps only public confirmed-live videos, selects up to five with at least 500 *concurrent* viewers; only when none qualify does it fall back to the top five by current viewers, then total views, then original search rank. Lifetime views never satisfy the 500-live-viewer threshold.
- Selected ingest is restricted to verified 480p–720p video; streams below 480p or with unknown video height are rejected.

# QUANT PILOT implementation status — current source snapshot

## Implemented in source
- Windows CPU-local vision (Qwen3-VL 2B Q4) and audio ASR (Faster-Whisper base int8), up to ten capture feeds total (five NSE + five MT5), subject to adaptive CPU/RAM admission, subject to adaptive CPU/RAM admission and shared inference scheduling.
- YouTube preset/custom search every 15 minutes, per-video live-state check every 60 seconds, saved channels, current broadcast resolver and individual Start/Stop controls.
- Up to four time-ordered visual frames, channel-specific layout hints, exact literal field citations, broadcast identity checks and video-first/audio-independent command corroboration.
- Current spreadsheet/trade-log rows can support—but never override—the live chart. Advertisements/unrelated/unknown/stale/mismatched content force WAIT.
- Automatic DEMO and LIVE order routing without per-trade approval for Zerodha Kite, Angel One SmartAPI and IC Markets MT5.
- Durable NSE entry/exit order state, partial fills, stable tags, stop verification/recreation, residual protection, trailing/partial/full lifecycle and restart reconciliation.
- MT5 automatic entry/action queues, exact IC Markets server/account mode/symbol/ticket, EA-side trailing/partial/full exit and terminal journal receipts.
- Consolidated dashboard journal, per-feed controls, emergency halt, channel provenance and lifecycle events.
- Distinct synthesized DEMO and REAL sound alerts for confirmed entries, partial exits, full exits, protective-stop fills and emergency exits; idempotent alert journal prevents duplicate sounds on reconnect.
- Windows 10 14393 installer uses local CPU llama.cpp and preserves existing credentials/database/settings; Qwen integrity failure triggers fresh-download retry.
- Pre-migration SQLite backups use POSIX mode 0600 or a verified restrictive Windows NTFS DACL (current account, LocalSystem and local Administrators; inherited permissions removed).

## Validation performed in this build container
- Python backend compile and complete unit test suite: **275/275 passed** in this build container.
- JavaScript syntax checks: run during packaging.
- Installer source is inspected and package ZIP integrity checked.
- Windows ACL command sequence is covered by a mocked regression test; a live Windows ACL test was not possible in this build container.

## Not validated in this environment
- Actual Windows 10 build 14393 install/runtime, live NTFS ACL application on the target PC, model throughput and 24/7 soak.
- Real Zerodha/Angel One broker login, order acceptance, exchange fills, account-specific order types/static-IP registration.
- MetaEditor MQL5 compile and actual IC Markets DEMO/REAL terminal orders/fills/exits.
- Compiled Android APK (source and Actions workflow are included).
- YouTube ad-skip click (not supported by the documented player API; app classifies ad breaks and pauses analysis).

This is a source release with fixture/fake-adapter tests, not a broker-certified production deployment. Do not mistake a passing unit test or an order request for a broker-confirmed fill.

Sound note: browser autoplay policies require the dashboard to be open and one user interaction (for example, clicking Start on a stream) before sound playback. The Fill sounds toggle is ON by default.

- Windows PowerShell unittest execution now uses Start-Process with separate stdout/stderr redirection. Normal unittest progress on stderr cannot become NativeCommandError; the process ExitCode alone decides pass/fail. Full stdout/stderr are retained in the Windows log directory.

- Windows Git staged-whitespace normalization added; strict cached diff validation retained.


## Windows retry and channel-catalogue correction (2026-12-18)
- The shipped 34-channel catalogue test now isolates the immutable default catalogue from the user's restored runtime channel file. A separate regression test verifies that custom saved channels are still merged, while they no longer change the 13 NSE-only / 20 MT5-only / 1 shared baseline assertion.
- Installer retries reuse the existing `%USERPROFILE%\QUANT-PILOT-WINDOWS` Git checkout and Python `.venv` when its origin matches the project. `git reset --mixed` updates the base without deleting working-tree files or local runtime state.
- The installer checks installed package versions and skips pip installation when requirements already match; it no longer upgrades pip on every retry.
- Existing Qwen GGUF files are checked for minimum size and `GGUF` magic. When both cached model files pass, the Hugging Face API/download step is skipped.
- Faster-Whisper, dependency and Hugging Face checks use redirected child-process output so warnings do not become terminating PowerShell errors.
- The complete source suite passes 233 tests in the build container. Windows PowerShell execution and actual on-device model loading remain unverified here.

## Windows launcher parser fix — 2026-12-18

Removed an accidental adjacent-string concatenation that appended the `INSTALL_QUANT_PILOT.bat` body to `scripts/start_windows.ps1`. Added a regression test ensuring PowerShell and batch launchers remain separate.

Windows start launcher parser fix: `scripts/start_windows.ps1` is now a pure PowerShell script; the installer and start/stop batch launchers remain separate `.bat` files. Regression tests compare the packaged PowerShell script with its generator template.
### Windows repeat-start behavior

`START_QUANT_PILOT.bat` and `scripts/start_windows.ps1` are idempotent: when port 8000 already serves this QUANT PILOT build, they reuse it, verify/start the local Qwen service, and open the dashboard instead of attempting a second Uvicorn process. An unrelated listener is identified with PID/process details and is never terminated automatically.

## Adaptive multi-feed scheduling update — 2026-12-18
- The current release has a hard ceiling of 10 capture workers total (five NSE_OPTIONS and five MT5). The actual admission limit is reduced from live available RAM and CPU pressure; a low-resource state can restrict new starts to five, three, two or one. Shared vision and speech inference remains single-flight, so this is not ten simultaneous real-time AI analyses.
- Workers do not load separate copies of Qwen or Whisper. Both call the backend-owned single vision semaphore and single transcription semaphore. Video/audio capture is concurrent; Qwen reviews are staggered by worker start time, paced using measured model duration, and slowed further when CPU/RAM pressure rises. Stale jobs are discarded instead of queueing indefinitely.
- The first active worker receives an early first review; additional workers receive separate time slots. This avoids the former initial 45–90 second delay before first visual analysis.
- Dashboard active count, limit, CPU and free RAM are dynamic. YouTube search errors display per-query details. Failed worker rows expose redacted log details and a Retry button.
- The discovery scheduler fills all available slots up to the current adaptive limit and reconciles each exact video independently.


## Adaptive concurrent livestream dashboard correction — 2026-12-18
- Target i3-7100 / 8 GB profile has a 10-feed capture ceiling (5 NSE + 5 MT5), using shared single-flight Qwen and Whisper lanes. Each worker samples 0.25 FPS from a verified 480p–720p source, decodes keyframes for preview, and review slots are staggered. Admission and review cadence adapt to measured host pressure and Qwen latency.
- Legacy unversioned one-feed settings migrate to a ten-feed capture ceiling; explicitly versioned user choices remain respected. New workers are admitted only while the live resource ceiling permits.
- The dashboard displays the actual CPU/RAM-derived feed limit, per-query YouTube search errors, and redacted worker startup logs. Dead `ERROR` workers show Retry rather than a useless Stop; live workers remain stoppable even if their status label is stale. Stop-all and channel removal now inspect process liveness instead of trusting stale status labels.
- First-frame startup now backs off while FFmpeg publishes its first JPEG, avoiding rapid repeated status polling during a blank stream start.
- Fast update path (`UPDATE_QUANT_PILOT.bat`) reuses the existing venv and warm model cache; full first-time installer is not required for source updates.
- Current Python suite: **275/275 passed**; Python compile, browser JavaScript syntax and source-contract validation passed in the build container.


## 2026-12-18 · 10-feed + popularity-filter update

- Hard capture ceiling: 10 active YouTube sessions total, with a per-market cap of 5 NSE_OPTIONS and 5 MT5. Existing legacy settings are migrated to the new versioned 10-feed default.
- The local Qwen vision and Faster-Whisper lanes remain single-flight and shared across workers. Visual reviews are time-sliced; this is not ten simultaneous real-time AI analyses on the dual-core / 8 GB target PC. Runtime headroom downshifts admission for new workers. Existing workers are not automatically stopped when the downshift occurs.
- YouTube results must be public and currently live. Prefer the top five with at least 500 **concurrent live viewers**, sorted by current viewers. Only if no result in the query reaches 500 does discovery fall back to the five most popular live results, sorting by concurrent viewers, then total views, then YouTube search order.
- Video format selection now requires a verified 480p–720p track. There is no below-480p fallback. Frames are sampled from keyframes at low FPS and resized no smaller than the 854×480 landscape 480p floor.
- The 10-feed ceiling and popularity ranking have deterministic unit tests; sustained performance, 10 concurrent YouTube connections, and hardware decode behavior still require validation on the user's Windows PC.
