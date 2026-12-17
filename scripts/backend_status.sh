#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
PORT="${QP_PORT:-8000}"
URL="${QUANT_PILOT_API_BASE:-http://127.0.0.1:$PORT}"
if ! command -v curl >/dev/null 2>&1; then
  echo "curl is missing; run: pkg install curl -y"
  exit 1
fi
curl -fsS "$URL/api/health" | python -m json.tool
