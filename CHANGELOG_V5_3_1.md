> Historical release notes only. Superseded by the current automatic DEMO/LIVE implementation documented in README.md.

# QUANT PILOT V5.4.0 change log

- Added a visible dashboard panel that displays the actual latest JPEG screen frame received from the native Android companion.
- Native MediaProjection service uploads each sampled JPEG to the local Termux backend, independently of Gemini Live connectivity.
- Added `POST /api/capture/frame`, `GET /api/capture/latest-frame`, and `GET /api/capture/latest-frame.jpg`.
- Backend retains only the newest frame in RAM; restarting Uvicorn clears the preview. It does not archive screen recordings or frames to disk.
- Dashboard polls frame metadata every second, refreshes the image only when sequence changes, and distinguishes waiting, live, stale and backend-unavailable states.
- Updated native app to version 1.1.1 / versionCode 3.
- Existing Gemini 3.8 Live capture/review architecture retained. Real broker order placement remains hard-locked.
