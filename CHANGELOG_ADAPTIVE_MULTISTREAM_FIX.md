# Adaptive multi-livestream and dashboard diagnostics update

## Current release correction — 2026-12-18
- Current capture ceiling: 10 workers total, maximum five NSE_OPTIONS and five MT5; live RAM/CPU admission may lower the number of new starts.
- Current-live YouTube results are ranked by `concurrent_view_count`; only results at or above 500 count as qualified. If at least one qualifies, only qualified results are returned (up to five). If none qualify, the top five current-live results are selected by concurrent viewers when known, total views, then original search order.
- Video ingest is restricted to verified 480p–720p; there is no below-480p fallback.
- Shared Qwen and Whisper inference remains single-flight and staggered; ten simultaneous real-time AI analyses are not claimed.

### Historical two-feed snapshot (superseded)

## Windows target profile
- Supports up to two simultaneous livestream ingest workers on the Intel Core i3-7100 / 8 GB PC when measured CPU and available RAM permit. It does not launch separate Qwen/Whisper model instances per feed.
- Both feeds capture video/audio independently and call one backend-owned Qwen lane plus one backend-owned Faster-Whisper lane. Vision review slots are staggered by worker start time, use measured Qwen latency, and widen under CPU/RAM pressure. Audio windows use the same shared bounded transcription lane. Stale evidence is dropped; inference is not allowed to grow an unbounded backlog.
- If total RAM, free RAM or CPU pressure crosses the configured thresholds, the admission ceiling falls to one for new starts. Existing feeds are not force-killed; their reviews slow under resource pressure.
- The previous runtime settings file without a schema version migrates the old one-feed limit to the new ten-feed capture ceiling. An explicit newer user-selected limit is preserved.

## Dashboard and diagnostics
- Active feed counts and hardware ceiling now show the resource-adaptive value rather than a fixed 0/1.
- YouTube discovery runs preset/custom queries with bounded concurrency and presents each query's real error text rather than only the number of failed searches.
- Failed worker cards show a redacted worker-log tail and expose Retry instead of showing a Stop action for a dead process.
- A discovered channel found for both NSE and MT5 has its categories merged rather than being stored as a single-market channel.

## Validation
- Added tests for two independent worker sessions, dynamic admission, discovery filling two slots, shared review slot order, CPU/RAM-based review pacing, search error reporting, channel category merging and worker-log redaction.
- Python test suite, compile checks, browser JavaScript syntax checks and source contract validation were run from the package snapshot. The Windows host, actual YouTube search and real-time model throughput still require validation on the target PC.
