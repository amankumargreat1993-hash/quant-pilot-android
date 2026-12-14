# QUANT PILOT V5.4.0 — source validation report

## Passed in this build environment
- `python -m py_compile backend/main.py`
- `node --check` for `app.js`, `live-monitor.js`, and `capture-preview.js`
- Android manifest XML parsed successfully
- JavaScript DOM ID audit: all directly referenced IDs are present in index.html
- TestClient smoke test: health returns v5.4.0; empty capture status returns `NO_COMPANION_HEARTBEAT`; posted test heartbeat returns `COMPANION_ONLINE_NO_FRESH_FRAME` with screen dimensions and local/upload frame counts
- Live account summary correctly blocks when a broker is not logged in / SDK unavailable
- Backend routes continue to hard-lock real order submission (423 after schema-valid request)
- Frame preview has distinct states for no companion, companion online/no frame, captured-on-phone but upload issue, fresh frame, stale frame and backend unavailable
- `.gitignore` excludes `.env`, SQLite databases, local credentials/tokens, build outputs and keystores

## Not validated / not claimed
- Android Java has not been compiled in this environment because Android SDK/Gradle are unavailable here. GitHub Actions workflow is included to compile the debug APK.
- No physical Moto G45 / Android 15 MediaProjection run was performed. Screen permission, frame upload, battery management and audio source must be tested on the phone.
- No live Zerodha or Angel One login, option quote, funds/positions, or Gemini authenticated request was performed. Those depend on private user credentials and accounts.
- No real API order placement is enabled.

## Capture specification
Android MediaProjection supplies the actual device display surface. The app samples about one frame each second, resizes to max 1920 px and JPEG quality 85 for transmission. This is not lossless, pixel-perfect, or full refresh-rate screen recording. Gemini Live processes video input at 1 FPS. Android protected content can be black/omitted.
- Backend updater preservation test passed against a disposable target: it created a timestamped backup, copied the new backend/static assets, and left sentinel `.env` and SQLite files unchanged.

## Final packaging checks
- Final source archive created and `unzip -t` passed.
- Source archive excludes `.env`, local SQLite databases, Python caches, Android build output, signing keys and `.git` data.
- TestClient smoke test used a synthetic JPEG-shaped test payload only to verify the backend receive/store/retrieve flow; it does not prove the physical phone capture.
- Live-order route returned HTTP 423 for a schema-valid test order body. No broker order request was transmitted.
- The updater preservation test passed with sentinel `.env` and SQLite files on a disposable backend.
- Android Gradle build was not run in this environment (Android SDK/Gradle unavailable). GitHub Actions is the supplied build route; its first run must be checked for a successful APK artifact.
