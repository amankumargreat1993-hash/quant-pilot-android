# Adaptive multi-livestream scheduling — 2026-12-18

## Superseded two-feed snapshot
The initial same-day package used a two-feed default. That intermediate limit was superseded by the 10-feed capture ceiling documented below.


- Replaced the old hard one-feed ceiling with up to two concurrent FFmpeg video/audio ingest sessions on the i3-7100 / 8 GB target, subject to live CPU and available-RAM headroom.
- Qwen and Whisper remain one shared inference pipeline each; requests are staggered across feed slots and paced by measured visual latency and current resource pressure.
- Preserved 50 saved channel definitions and 15-minute live searches. The scheduler fills each currently available slot and continues to verify individual live videos.
- Dashboard feed counts and limit are dynamic. Search failures show the exact query and error. Failed workers expose redacted startup-log tails; live workers have Stop and dead workers have Retry.
- Corrected ownership checks so a reused Windows PID is not counted as a QUANT PILOT stream. A live but error-labelled process remains in the shared inference schedule and remains stoppable.
- Fast updater snapshots existing source before updating. If validation or startup fails, it restores prior source and restarts the previous watchdog without touching the `.env`, venv, Qwen cache, secrets, saved channels, settings or trade database.


## 10-feed capture + YouTube popularity selection (2026-12-18)

- Up to 10 active capture sessions total; 5 per market category (NSE_OPTIONS/MT5).
- Shared single-flight Qwen/Whisper inference; AI reviews are staggered and downshift on host pressure.
- YouTube selects up to five public current-live videos with 500+ concurrent viewers; when none qualify, it falls back to the top five current-live results by popularity.
- Source format is verified 480p–720p only; below-480p fallback is prohibited.
