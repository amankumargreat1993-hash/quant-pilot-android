#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
PID_FILE="$BACKEND_DIR/.stream_ingest.pid"
LOG_FILE="$BACKEND_DIR/.stream_ingest.log"
API_BASE="${QUANT_PILOT_API_BASE:-http://127.0.0.1:8000}"

if [[ -f "$PID_FILE" ]]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ "$PID" =~ ^[0-9]+$ ]] && kill -0 "$PID" 2>/dev/null; then
    echo "Stream ingest process: RUNNING (PID $PID)"
  else
    echo "Stream ingest process: STOPPED (stale PID file)"
  fi
else
  echo "Stream ingest process: NOT STARTED"
fi

echo
echo "===== BACKEND CAPTURE STATUS ====="
if command -v curl >/dev/null 2>&1 && curl -fsS "$API_BASE/api/capture/status" | python -m json.tool 2>/dev/null; then
  :
else
  echo "Backend status unavailable at $API_BASE"
fi

echo
echo "===== RECENT STREAM LOG ====="
if [[ -f "$LOG_FILE" ]]; then
  tail -n 35 "$LOG_FILE"
else
  echo "No stream log yet."
fi
