#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
PY_FILE="$BACKEND_DIR/stream_ingest.py"
PID_FILE="$BACKEND_DIR/.stream_ingest.pid"
LOG_FILE="$BACKEND_DIR/.stream_ingest.log"
API_BASE="${QUANT_PILOT_API_BASE:-http://127.0.0.1:8000}"

STREAM_URL="${1:-}"
SOURCE_ASSET="${2:-XAUUSD}"
UNDERLYING="${3:-NIFTY}"
FPS="${QP_STREAM_FPS:-2}"
GEMINI_FPS="${QP_GEMINI_FPS:-1}"
MAX_SIDE="${QP_STREAM_MAX_SIDE:-1280}"
JPEG_QUALITY="${QP_STREAM_JPEG_QUALITY:-85}"
REVIEW_SECONDS="${QP_STREAM_REVIEW_SECONDS:-8}"

if [[ -z "$STREAM_URL" ]]; then
  read -r -p "Paste the public YouTube livestream URL: " STREAM_URL
fi
if [[ -z "$STREAM_URL" ]]; then
  echo "ERROR: YouTube livestream URL is required."
  exit 2
fi

if [[ ! -f "$PY_FILE" ]]; then
  echo "ERROR: backend/stream_ingest.py is missing. Apply the QUANT PILOT stream-ingest patch first."
  exit 1
fi

if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  OLD_CMD=""
  if [[ "$OLD_PID" =~ ^[0-9]+$ ]] && [[ -r "/proc/$OLD_PID/cmdline" ]]; then
    OLD_CMD="$(tr '\0' ' ' < "/proc/$OLD_PID/cmdline" 2>/dev/null || true)"
  fi
  if [[ "$OLD_PID" =~ ^[0-9]+$ ]] && kill -0 "$OLD_PID" 2>/dev/null && [[ "$OLD_CMD" == *"stream_ingest.py"* ]]; then
    echo "QUANT PILOT stream ingest is already running (PID $OLD_PID)."
    echo "Use: bash scripts/stream_status.sh"
    echo "Stop it with: bash scripts/stop_stream.sh"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

if [[ -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$BACKEND_DIR/.venv/bin/python"
else
  PYTHON_BIN="$(command -v python || command -v python3 || true)"
fi
if [[ -z "$PYTHON_BIN" ]]; then
  echo "ERROR: Python is not installed. Run: pkg install python -y"
  exit 1
fi
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ERROR: FFmpeg is not installed. Run: pkg install ffmpeg -y"
  exit 1
fi
if ! command -v deno >/dev/null 2>&1; then
  echo "ERROR: Deno is required by current yt-dlp YouTube JavaScript challenge support. Run: pkg install deno -y"
  exit 1
fi
if ! "$PYTHON_BIN" -c 'import httpx, websockets, yt_dlp, yt_dlp_ejs' >/dev/null 2>&1; then
  echo "ERROR: Python dependencies are missing. Install into this Python environment with:"
  echo "  $PYTHON_BIN -m pip install --upgrade 'yt-dlp[default]' httpx 'websockets>=14,<17'"
  exit 1
fi

if ! command -v curl >/dev/null 2>&1; then
  echo "ERROR: curl is not installed. Run: pkg install curl -y"
  exit 1
fi
if ! curl -fsS "$API_BASE/api/health" >/dev/null 2>&1; then
  echo "ERROR: QUANT PILOT backend is not responding at $API_BASE."
  echo "Start it in another Termux session with:"
  echo "  cd '$BACKEND_DIR' && python -m uvicorn main:app --host 127.0.0.1 --port 8000 --log-level info"
  exit 1
fi

# Avoid two capture sources overwriting one another's latest frame.
CAPTURE_JSON="$(curl -fsS "$API_BASE/api/capture/status" 2>/dev/null || echo '{}')"
ACTIVE_SOURCE="$(printf '%s' "$CAPTURE_JSON" | "$PYTHON_BIN" -c 'import json,sys; d=json.load(sys.stdin); c=d.get("companion") or {}; print(c.get("broker") or "")' 2>/dev/null || true)"
COMPANION_ONLINE="$(printf '%s' "$CAPTURE_JSON" | "$PYTHON_BIN" -c 'import json,sys; d=json.load(sys.stdin); print("yes" if d.get("companion_online") else "no")' 2>/dev/null || echo no)"
if [[ "$COMPANION_ONLINE" == "yes" ]]; then
  echo "ERROR: A capture companion is still heartbeating (source: ${ACTIVE_SOURCE:-unknown})."
  if [[ "$ACTIVE_SOURCE" == "STREAM_INGEST" ]]; then
    echo "A direct stream process may already be active or its final heartbeat has not expired yet."
  else
    echo "A legacy capture companion heartbeat is active. Stop that old companion; V5.7.0 uses direct yt-dlp + FFmpeg ingest."
  fi
  echo "Wait until companion_online becomes false, then start direct ingest again."
  echo "This prevents multiple sources overwriting the same latest-frame preview."
  exit 1
fi

mkdir -p "$BACKEND_DIR"
if command -v termux-wake-lock >/dev/null 2>&1; then
  termux-wake-lock || true
  echo "Android CPU wake lock requested."
else
  echo "NOTE: termux-wake-lock is unavailable. For screen-off operation, install Termux:API and run:"
  echo "  pkg install termux-api -y"
  echo "Then install the matching Termux:API Android app and retry."
fi

nohup "$PYTHON_BIN" "$PY_FILE" \
  --url "$STREAM_URL" \
  --api-base "$API_BASE" \
  --source-asset "$SOURCE_ASSET" \
  --underlying "$UNDERLYING" \
  --fps "$FPS" \
  --gemini-fps "$GEMINI_FPS" \
  --max-side "$MAX_SIDE" \
  --jpeg-quality "$JPEG_QUALITY" \
  --review-seconds "$REVIEW_SECONDS" \
  </dev/null >>"$LOG_FILE" 2>&1 &
PID=$!
echo "$PID" > "$PID_FILE"
sleep 3
if kill -0 "$PID" 2>/dev/null; then
  echo ""
  echo "QUANT PILOT direct livestream ingest started."
  echo "PID: $PID"
  echo "Source asset: $SOURCE_ASSET | App underlying: $UNDERLYING"
  echo "Execution mode: global dashboard DEMO/LIVE setting; validated video-first/audio-confirmed instructions route automatically."
  if [[ "$SOURCE_ASSET" != "$UNDERLYING" ]]; then
    echo "ASSET MISMATCH: structured reviewer is hard-gated to NO_TRADE."
  fi
  echo "Frames: target ${FPS}/sec | shared local vision scheduler | audio: 16 kHz mono PCM"
  echo "Log: $LOG_FILE"
  echo "Check: bash scripts/stream_status.sh"
  echo "Stop:  bash scripts/stop_stream.sh"
else
  rm -f "$PID_FILE"
  echo "ERROR: Stream ingest exited during startup. Last log lines:"
  tail -n 50 "$LOG_FILE" 2>/dev/null || true
  if command -v termux-wake-unlock >/dev/null 2>&1; then termux-wake-unlock || true; fi
  exit 1
fi
