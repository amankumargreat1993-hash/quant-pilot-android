# QUANT PILOT

**Project owner: Aman Kumar**
**Release candidate: V5.7.0 — Demo-only**

Start here:

- [`MASTER_PROJECT_PROMPT.md`](MASTER_PROJECT_PROMPT.md) — consolidated engineering mission and product requirements.
- [`README_ANDROID.md`](README_ANDROID.md) — project overview and release boundaries.
- [`STREAM_INGEST_TERMUX.md`](STREAM_INGEST_TERMUX.md) — Android/Termux install, backend and direct YouTube ingest.
- [`MULTI_STREAMS_ICMARKETS_MT5.md`](MULTI_STREAMS_ICMARKETS_MT5.md) — multi-stream system and broker separation.
- [`WINDOWS_MT5_SETUP.md`](WINDOWS_MT5_SETUP.md) — IC Markets MT5 Windows terminal setup.
- [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md) and [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md) — what is implemented and what still requires real-device/terminal acceptance.

**Safety:** this release is for live market-data monitoring and Demo/paper execution only. Real-money order execution is hard-locked. The phone is a remote dashboard/controller; livestream media is ingested directly in Termux using yt-dlp + FFmpeg.
