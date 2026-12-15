# QUANT PILOT — Direct YouTube Stream Ingest (Termux)

This patch adds a direct livestream source to the existing QUANT PILOT backend. It does **not** change the dashboard route, the existing JPEG preview API, the Gemini Live proxy, broker adapters, or the DEMO/REAL/kill-switch controls.

## What changes

- `backend/stream_ingest.py` resolves the public YouTube livestream with `yt-dlp` and decodes it with FFmpeg.
- FFmpeg creates JPEG frames at **2 FPS**, maximum dimension **1280 px**, JPEG quality **85** by default.
- FFmpeg decodes audio to **16 kHz, mono, signed 16-bit PCM**; the client sends 100 ms chunks.
- Every frame is posted to the existing `POST /api/capture/frame` endpoint. The dashboard keeps using the same latest-frame preview.
- Audio and sampled video frames are sent to the existing `ws://127.0.0.1:8000/ws/gemini-live` proxy using the same `realtimeInput.audio` and `realtimeInput.video` message shapes as the Android capture service.
- Gemini Live video is sampled at **1 FPS** by default; the dashboard receives 2 FPS.
- Final transcript segments and structured review results are saved through the existing `/api/stream/live-event` route.
- The structured reviewer is called every 8 seconds using the latest direct-stream JPEG, and skips review if the latest frame is more than 3.5 seconds old.
- The source asset and capture source are passed to the backend. If the actual stream asset differs from the app's selected NIFTY/BANKNIFTY underlying, the backend hard-gates the result to **NO_TRADE**. Independently, every `YOUTUBE_DIRECT_STREAM` request skips `maybe_auto_execute()` entirely—even when the source asset matches—so this ingest path is advisory-only and cannot initiate automated orders. The client applies a second execution-disabled guard.
- The stream client reports `mode=DEMO` and `broker=STREAM_INGEST` in its heartbeat. It never calls broker/order endpoints and never changes `LIVE_ORDERS_ENABLED`, `AUTO_EXECUTE`, REAL/DEMO settings, or the kill switch. Existing Android/other API behavior remains unchanged.
- `start_stream.sh`, `stop_stream.sh`, and `stream_status.sh` provide simple Termux controls. A PID file and runtime log are kept under `backend/` and added to `.gitignore`.

## What it does not do

- It does not capture the phone display, use MediaProjection, read the microphone, or depend on YouTube being full-screen.
- The resolver accepts YouTube / youtu.be URLs only. It does not bypass DRM, membership restrictions, private-video access, or YouTube access controls. Use a livestream you are entitled to access and comply with the platform's terms.
- It does not guarantee uninterrupted ingest. Android can still kill background processes, suspend networking, or lose connectivity. Termux wake lock plus unrestricted battery use reduces that risk but does not make a phone a guaranteed 24/7 server.
- It does not make the NIFTY/BANKNIFTY option reviewer a gold/forex strategy. For example, with `source_asset=XAUUSD` and `underlying=NIFTY`, the reviewer is forced to NO_TRADE. The chart/audio can still be ingested and displayed.

## 1. Install the patch into your existing checkout

Extract this patch bundle, then run from Termux. Example assumes the ZIP was downloaded to `~/storage/downloads/`:

```bash
cd ~/quant-pilot-android-main
unzip -o ~/storage/downloads/quant_pilot_stream_ingest_patch.zip -d ~/qp_stream_patch
python ~/qp_stream_patch/quant_pilot_stream_ingest_patch/apply_patch.py "$PWD"
```

If your unzip folder name differs, adjust only the path to `apply_patch.py`.

The installer:

1. Confirms the expected backend source anchors before touching files.
2. Creates a backup of `backend/main.py` outside the Git repository under `~/.quant-pilot-backups/`.
3. Adds `source_asset` and `capture_source` to `/api/analyze-stream`; mismatched assets become NO_TRADE.
4. Adds a server-side direct-stream advisory-only gate that does not call `maybe_auto_execute()` for `YOUTUBE_DIRECT_STREAM`, even if someone later changes live-order settings. Native Android requests continue through the existing execution path.
5. Installs `backend/stream_ingest.py` and the three shell scripts, and adds `yt-dlp[default]` to backend requirements.
6. Ignores runtime PID/log files in `.gitignore`.

It does **not** read, copy, print, overwrite, or commit `backend/.env`.

## 2. Install Termux dependencies (one time)

```bash
termux-setup-storage
pkg update -y
pkg install unzip python ffmpeg curl deno termux-api -y
cd ~/quant-pilot-android-main
if [ -x backend/.venv/bin/python ]; then PY=backend/.venv/bin/python; else PY=python; fi
"$PY" -m pip install --upgrade 'yt-dlp[default]' httpx 'websockets>=14,<17'
deno --version
"$PY" -m yt_dlp --version
```

`deno` is required for current yt-dlp YouTube JavaScript-challenge support (minimum yt-dlp-supported Deno version is 2.3.0). The `yt-dlp[default]` extra installs the matching `yt-dlp-ejs` challenge scripts. `termux-api` is optional for ingest, but is used for the Android CPU wake lock if the companion Termux:API Android app is also installed. Keep Termux and Termux:API from the same trusted distribution/source. The start script uses `backend/.venv/bin/python` when present; otherwise it uses Termux's `python`.

## 3. Verify the patch and existing backend config

```bash
cd ~/quant-pilot-android-main
if [ -x backend/.venv/bin/python ]; then PY=backend/.venv/bin/python; else PY=python; fi
"$PY" -m py_compile backend/main.py backend/stream_ingest.py
"$PY" -m unittest discover -s tests -p 'test_stream_ingest_direct.py' -v
"$PY" - <<'PY'
from dotenv import dotenv_values
c = dotenv_values('backend/.env')
print('GEMINI_MODEL:', c.get('GEMINI_MODEL'))
print('GEMINI_LIVE_MODEL:', c.get('GEMINI_LIVE_MODEL'))
PY
```

Expected model configuration for the current project setup:

```text
GEMINI_MODEL: gemini-3.5-flash-lite
GEMINI_LIVE_MODEL: gemini-3.8-live
```

Start the existing backend in a separate Termux session (or leave the current healthy backend running):

```bash
cd ~/quant-pilot-android-main/backend
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python; fi
"$PY" -m uvicorn main:app --host 127.0.0.1 --port 8000 --log-level info
```

Verify it from another Termux session:

```bash
curl -s http://127.0.0.1:8000/api/health
```

The response should have `ok=true`, `live_ai_configured=true`, `live_ai_model=gemini-3.8-live`, and `clip_ai_model=gemini-3.5-flash-lite`.

## 4. Stop native phone screen capture before using direct ingest

Open the QUANT PILOT Capture APK and stop its current capture service. This prevents MediaProjection frames and direct livestream frames from racing to overwrite the same latest-frame endpoint. The start script checks `/api/capture/status` and refuses to run while any old companion heartbeat is still online; wait until `companion_online` becomes `false` before retrying.

You do not need to uninstall the APK. It is simply not used as a video/audio capture source in this mode.

## 5. Start a YouTube livestream

From the project root:

```bash
cd ~/quant-pilot-android-main
bash scripts/start_stream.sh "https://www.youtube.com/watch?v=YOUR_LIVE_VIDEO_ID" XAUUSD NIFTY
```

Arguments:

1. YouTube livestream URL.
2. Actual chart/source asset (`XAUUSD` in this example).
3. App underlying (`NIFTY` or `BANKNIFTY`).

The source asset is an explicit operator setting, not an AI-detected value. Confirm the chart symbol in the livestream before starting and pass the correct value; do not label a gold/forex/crypto stream as NIFTY. If the URL is omitted, the script prompts for it. Defaults are `XAUUSD` and `NIFTY`.

Because `XAUUSD` does not equal `NIFTY`, the chart still appears in the same dashboard and its audio is transcribed, but the structured reviewer is forced to **NO_TRADE**. This is deliberate: gold prices must never be interpreted as NIFTY option premiums.

## 6. Check status and logs

```bash
cd ~/quant-pilot-android-main
bash scripts/stream_status.sh
```

Live log:

```bash
tail -f ~/quant-pilot-android-main/backend/.stream_ingest.log
```

Expected log milestones include:

- `Backend OK`
- `Resolving the current YouTube livestream media URLs with yt-dlp`
- `Resolved stream: ...`
- `Gemini Live connected (gemini-3.8-live)`
- `Ingest active ...`
- `TRANSCRIPT: ...`
- `STRUCTURED REVIEW: NO_TRADE ...` when the actual asset is XAUUSD and app underlying is NIFTY

The existing local dashboard remains at `http://127.0.0.1:8000`.

## 7. Stop the stream

```bash
cd ~/quant-pilot-android-main
bash scripts/stop_stream.sh
```

The process handles SIGTERM, stops FFmpeg, closes the Gemini websocket, marks its heartbeat disconnected, removes its PID file, and releases the Termux wake lock if available.

## 8. Useful optional tuning

Defaults are conservative for a phone:

```bash
QP_STREAM_FPS=2 QP_GEMINI_FPS=1 QP_STREAM_MAX_SIDE=1280 QP_STREAM_JPEG_QUALITY=85 QP_STREAM_REVIEW_SECONDS=8 \
bash scripts/start_stream.sh "https://www.youtube.com/watch?v=YOUR_LIVE_VIDEO_ID" XAUUSD NIFTY
```

Allowed ranges:

- Dashboard frame rate: 0.5–5 FPS.
- Gemini video frame rate: 0.5–1 FPS.
- Maximum frame dimension: 960–1920 px.
- JPEG quality: 60–95.
- Structured review interval: 5–60 seconds.

For lower phone load, reduce dashboard FPS to 1 and maximum dimension to 960. A higher dashboard frame rate does not make Gemini Live reason faster; Gemini video is capped at 1 FPS by default.

## 9. Android screen-off reliability

- The start script calls `termux-wake-lock` when available.
- Set Android Settings → Apps → Termux → Battery usage to Unrestricted (wording may vary).
- Keep Wi-Fi/mobile data available and disable battery saver during long sessions.
- Do not force-stop Termux. The phone screen can be locked, but the OS/network can still interrupt the process.
- If the stream ends or the media URLs expire, the client re-runs yt-dlp to resolve fresh URLs and reconnects with bounded backoff.

## 10. Git review and commit

After installation:

```bash
cd ~/quant-pilot-android-main
git status --short
git diff --check
git diff --stat
```

Review the diff, then commit only the source and docs:

```bash
git add backend/main.py backend/stream_ingest.py backend/requirements.txt scripts/start_stream.sh scripts/stop_stream.sh scripts/stream_status.sh .gitignore STREAM_INGEST_TERMUX.md tests/test_stream_ingest_direct.py
git commit -m "Add direct YouTube livestream ingest for Termux"
git push origin main
```

Do not add `backend/.env`, API keys, `.stream_ingest.pid`, or `.stream_ingest.log`. No new APK build is required for this backend-only capture path. The phone Capture APK is no longer needed to acquire the livestream frames/audio. Keep it installed only if you still use its other controls; do not start its MediaProjection capture while direct ingest is active.
