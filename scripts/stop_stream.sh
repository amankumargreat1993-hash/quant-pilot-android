#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_FILE="$ROOT_DIR/backend/.stream_ingest.pid"

if [[ ! -f "$PID_FILE" ]]; then
  echo "No stream-ingest PID file found. The direct livestream client may already be stopped."
  if command -v termux-wake-unlock >/dev/null 2>&1; then termux-wake-unlock || true; fi
  exit 0
fi
PID="$(cat "$PID_FILE" 2>/dev/null || true)"
CMDLINE=""
if [[ "$PID" =~ ^[0-9]+$ ]] && [[ -r "/proc/$PID/cmdline" ]]; then
  CMDLINE="$(tr '\0' ' ' < "/proc/$PID/cmdline" 2>/dev/null || true)"
fi
if [[ ! "$PID" =~ ^[0-9]+$ ]] || ! kill -0 "$PID" 2>/dev/null || [[ "$CMDLINE" != *"stream_ingest.py"* ]]; then
  rm -f "$PID_FILE"
  echo "Removed stale PID file; no unrelated process was signalled."
else
  echo "Stopping QUANT PILOT stream ingest (PID $PID)..."
  kill -TERM "$PID" 2>/dev/null || true
  for _ in $(seq 1 10); do
    if ! kill -0 "$PID" 2>/dev/null; then break; fi
    sleep 1
  done
  if kill -0 "$PID" 2>/dev/null; then
    echo "Graceful stop timed out; sending SIGKILL."
    kill -KILL "$PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
  echo "Stream ingest stopped."
fi
if command -v termux-wake-unlock >/dev/null 2>&1; then
  termux-wake-unlock || true
fi
