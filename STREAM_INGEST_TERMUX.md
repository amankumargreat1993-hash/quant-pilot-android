# QUANT PILOT V5.7.0 — Direct YouTube livestream ingest in Termux

QUANT PILOT resolves publicly accessible YouTube channel/live URLs with `yt-dlp` and processes audio/video with FFmpeg inside Termux. The phone is the backend host and remote dashboard/controller. It does **not** need to play the livestream, capture its own screen, or use the microphone for this ingest route.

## 1. Termux dependencies

Use a current Termux installation and update packages:

```bash
pkg update -y && pkg upgrade -y
pkg install python ffmpeg deno git curl -y
```

Install project dependencies in the backend directory:

```bash
cd ~/quant-pilot-android-main/backend
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install --upgrade 'yt-dlp[default]' yt-dlp-ejs
```

The current YouTube resolver may require Deno and yt-dlp's JavaScript challenge support. YouTube availability and extractor behaviour can change; keep yt-dlp updated. This software does not bypass private/member-only streams, DRM, geographic controls, or account restrictions.

## 2. Configure credentials locally

Copy `backend/.env.example` to `backend/.env`, then edit it locally. Add only the API keys you actually use (`GEMINI_API_KEY`, Zerodha and/or Angel One credentials). Never paste API keys, broker passwords, PINs, TOTP seeds, or bridge tokens into chat or commit them to Git.

Set the safe defaults before the first run:

```env
MAX_RISK_PER_TRADE=1000
MAX_OPEN_POSITIONS=3
QP_MAX_ACTIVE_STREAMS=4
```

`MAX_RISK_PER_TRADE` is an estimated paper-trade stop-risk cap, not a guarantee against slippage, gaps, bad data or model errors. Review it before use.

## 3. Start backend and dashboard

In one Termux session:

```bash
cd ~/quant-pilot-android-main/backend
bash ../scripts/start_backend.sh
```

Open `http://127.0.0.1:8000` in Chrome on the Android phone. Use Chrome's **Add to Home screen** to make the dashboard easy to open. Keep Termux unrestricted from Android battery optimisation and, where available, use Termux:API wake-lock support for longer runs.

The start script checks whether a backend is already responding and checks port availability before launching. If port 8000 is already occupied, inspect the existing process before stopping anything; do not blindly kill an unknown process. Check with:

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

## 4. Run multi-channel streams

The dashboard has up to **50 saved channel entries** and a hard limit of **8 active workers**; the default is **4**. Start with one stream, then 2–4. Every active stream/category pair has a separate stream ID, FFmpeg pipeline, Gemini Live session, transcript context, frame preview, presenter instruction ledger, heartbeat and log. `BOTH` channels create separate NSE and MT5 sessions.

Tune the resource settings only after measurement:

```env
QP_MAX_ACTIVE_STREAMS=4
QP_MULTI_STREAM_FPS=1
QP_MULTI_GEMINI_FPS=0.5
QP_MULTI_MAX_SIDE=960
QP_MULTI_JPEG_QUALITY=78
QP_MULTI_REVIEW_SECONDS=15
```

Fifty saved entries do not represent a promise that a phone or model subscription can sustain fifty simultaneous workers. CPU/RAM, thermal load, battery, network, YouTube extractor availability, Gemini quotas and costs set the practical maximum.

## 5. Single direct ingest helper (optional)

The multi-channel dashboard is the normal workflow. For a standalone worker, use the helper script with a public YouTube URL:

```bash
cd ~/quant-pilot-android-main
bash scripts/start_stream.sh 'https://www.youtube.com/@channel/live' XAUUSD NIFTY
bash scripts/stream_status.sh
bash scripts/stop_stream.sh
```

The `SOURCE_ASSET` and NSE underlying must match for an NSE signal; an asset mismatch forces `NO_TRADE`. Prefer multi-stream UI for the separate MT5 symbol selection.

## 6. What authorizes a Demo action

The multimodal model may review charts, audio, visible spreadsheet cells and transcript context, but its general `REVIEW_SIGNAL` is advisory only. A separate presenter-command extractor must identify an explicit, current and unambiguous instruction; its evidence must match the transcript, confidence must pass the configured threshold, and structural/market validation must pass. Historical recaps, hypotheticals, negations, contradictions, stale spreadsheet rows, missing values, unsupported commands and duplicate instructions fail closed.

NSE Demo entries use fresh broker REST LTP and the configured risk/position limits. Presenter commands can modify a stop only to tighten it, modify a target, partially exit whole lots, fully exit, or cancel an exact pending same-session instruction. These actions change paper positions only; they do not send broker orders.

## 7. Stop and inspect

Use the dashboard to stop a selected stream or all multi-stream workers. For the standalone helper, use `bash scripts/stop_stream.sh` and inspect `bash scripts/stream_status.sh`. Do not delete the SQLite database or runtime channel/settings files when updating the project; they contain the audit ledger and user configuration.

## 8. Validation

Run on the phone after installation:

```bash
bash scripts/validate_source.sh
python -m unittest discover -s tests -v
```

The source tests do not replace an actual YouTube livestream, Gemini credentials, Zerodha/Angel One account login, or Windows/IC Markets Demo forward test.
