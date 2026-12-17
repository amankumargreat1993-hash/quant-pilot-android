# QUANT PILOT — YouTube stream ingest in Termux (V5.6.0)

QUANT PILOT can ingest a public YouTube channel/live URL directly using `yt-dlp` and FFmpeg. It does not use phone screen capture or the phone microphone for direct YouTube ingest. The V5.6.0 dashboard adds isolated multi-channel workers and a separate IC Markets MT5 review/bridge path.

## Recommended: dashboard-managed multi-stream mode

1. Install the Termux dependencies once:

   ```bash
   termux-setup-storage
   pkg update -y
   pkg install python ffmpeg curl deno termux-api -y
   cd ~/quant-pilot-android-main
   if [ -x backend/.venv/bin/python ]; then PY=backend/.venv/bin/python; else PY=python; fi
   "$PY" -m pip install --upgrade -r backend/requirements.txt
   ```

2. Start the backend in Termux:

   ```bash
   cd ~/quant-pilot-android-main/backend
   if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python; fi
   "$PY" -m uvicorn main:app --host 127.0.0.1 --port 8000 --log-level info
   ```

3. Open `http://127.0.0.1:8000` in Chrome and use **Multi-channel live monitor** at the top. Choose `NIFTY / BANKNIFTY options` or `MetaTrader 5 · IC Markets`, select the channel, confirm the URL and symbol, then tap **Start selected channel**. Repeat for each channel. The shared channel appears in both category dropdowns.

4. Check every channel in the status board. The dashboard shows its process state, Gemini status, frame/audio counters, last decision, confidence, transcript tail and optional independent frame preview. Use **Stop** for one worker or **Stop all** for all dashboard-managed workers.

5. Up to 50 channels can be registered and the active limit can be set from 1 to 50. The Android default is 4 simultaneous workers. Do not jump to 50 on the phone without checking CPU/RAM/thermal load, bandwidth and Gemini concurrent-session quotas/costs. Each worker resolves a YouTube stream, runs FFmpeg audio/video pipelines and owns a separate Gemini Live session.

## Single-stream legacy script

`scripts/start_stream.sh` remains available for one legacy direct stream:

```bash
cd ~/quant-pilot-android-main
bash scripts/start_stream.sh "https://www.youtube.com/watch?v=YOUR_LIVE_VIDEO_ID" NIFTY NIFTY
```

Arguments are YouTube URL, source asset, app underlying. For NIFTY use `NIFTY NIFTY`; for BANKNIFTY use `BANKNIFTY BANKNIFTY`. An XAUUSD stream in this NIFTY reviewer will be gated to NO_TRADE. The script uses the original shared capture frame and one worker PID/log. Do not use it as a substitute for the dashboard's multi-worker manager when running several streams.

```bash
bash scripts/stream_status.sh
bash scripts/stop_stream.sh
```

## Stream processing and NIFTY/BANKNIFTY Demo

Multi-stream workers default to 1 dashboard frame/sec, 0.5 Gemini video frames/sec, 960 px maximum side, JPEG quality 78 and structured review every 15 seconds. Frames, audio, transcripts, heartbeats, review state and status are isolated by channel/category session ID.

The NSE options path retains the existing strict rules: explicit current BUY CE/PE call, matching NIFTY/BANKNIFTY source asset, complete fields, confidence threshold, no contradiction, exact listed contract, fresh broker quote, quote-distance check, crossed SL/target check, position/risk limit and duplicate prevention. In DEMO, a qualifying call may create a simulated paper position. It never sends an order to Zerodha or Angel One. Real-account views and order routes remain hard-locked/read-only.

## IC Markets MT5 path

MT5 livestreams have a distinct symbol-aware reviewer and must not be interpreted as NIFTY option trades. The operator selects the IC Markets symbol (for example `XAUUSD` or the exact suffix-bearing symbol displayed in MT5 Market Watch). Only a current explicit call with symbol, direction, entry, stop-loss, target, valid price geometry and high reading confidence becomes a candidate.

A candidate is **not** an order. The dashboard requires **Queue for MT5 demo** and a second **Approve DEMO** action. The MQL5 EA then polls the authenticated queue from an IC Markets MT5 desktop terminal or Windows VPS. Read [`MULTI_STREAMS_ICMARKETS_MT5.md`](MULTI_STREAMS_ICMARKETS_MT5.md) for token configuration, terminal networking, EA compilation, risk inputs and forward-test instructions.

REAL MT5 execution is hard-locked by both the backend and EA in this version. MetaTrader 5 Android cannot run Expert Advisors; keep the EA on Windows desktop/VPS and use the mobile app only to monitor the same account.

## YouTube and device limitations

- Use a stream the account is entitled to access. The resolver does not bypass DRM, membership, private-video or YouTube access restrictions.
- The live URL must actually resolve to a playable livestream. Channel `/live` links can fail when the channel is offline; retry when live or paste the exact current live video URL.
- Android can kill/suspend background processes or networking. Termux wake lock and unrestricted battery use reduce interruptions but do not guarantee 24/7 service.
- A 50-worker limit means software support, not a guarantee that a phone or API subscription can sustain 50 concurrent decoders/model sessions.
- Do not expose the backend directly to the public internet. For a separate MT5 terminal, use a trusted private LAN/VPN and configure firewall/access controls. The MT5 bridge token must remain private.

## Safe configuration and Git

Runtime files such as `backend/.env`, `backend/.multi_stream_channels.json`, `backend/.multi_stream_settings.json`, `.multi_stream_secret`, `.mt5_bridge_secret`, logs and SQLite databases are local-only and excluded from Git. Never commit or send API keys, bridge tokens or broker credentials.

Run the checks before updating:

```bash
cd ~/quant-pilot-android-main
bash scripts/validate_source.sh
python -m unittest discover -s tests -v
git diff --check
```
