#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
HOST="${QP_BIND_HOST:-127.0.0.1}"
PORT="${QP_PORT:-8000}"

if [[ ! -f "$BACKEND_DIR/.env" ]]; then
  cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
  chmod 600 "$BACKEND_DIR/.env"
  echo "Created backend/.env from the safe example. Add your API credentials locally, then run this script again."
  exit 2
fi

if [[ -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$BACKEND_DIR/.venv/bin/python"
else
  PYTHON_BIN="$(command -v python || command -v python3 || true)"
fi
if [[ -z "$PYTHON_BIN" ]]; then
  echo "Python is missing. In Termux run: pkg install python -y"
  exit 1
fi
if ! "$PYTHON_BIN" -c 'import uvicorn, fastapi' >/dev/null 2>&1; then
  echo "Backend packages are missing. Run: $PYTHON_BIN -m pip install -r '$BACKEND_DIR/requirements.txt'"
  exit 1
fi

if command -v curl >/dev/null 2>&1 && curl -fsS "http://127.0.0.1:$PORT/api/health" >/tmp/quant-pilot-health.json 2>/dev/null; then
  VERSION="$("$PYTHON_BIN" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version","unknown"))' /tmp/quant-pilot-health.json 2>/dev/null || echo unknown)"
  if [[ "$HOST" == "127.0.0.1" || "$HOST" == "localhost" ]]; then
    echo "A QUANT PILOT backend is already responding on port $PORT (version $VERSION). Do not start a duplicate server."
    exit 0
  fi
  echo "A backend is already responding on 127.0.0.1:$PORT (version $VERSION), but it may not be bound to the LAN."
  echo "Stop that Uvicorn process with CTRL+C in its original Termux session, then rerun with QP_BIND_HOST=$HOST."
  exit 3
fi

if ! "$PYTHON_BIN" - "$HOST" "$PORT" <<'PY'
import socket, sys
host, port = sys.argv[1], int(sys.argv[2])
sock = socket.socket()
try:
    sock.bind((host, port))
except OSError as exc:
    print(f"Port {port} is already occupied ({exc}). Inspect the owning process before stopping it.")
    raise SystemExit(1)
finally:
    sock.close()
PY
then
  exit 1
fi

cd "$BACKEND_DIR"
echo "Starting QUANT PILOT 5.7.0 at $HOST:$PORT"
if [[ "$HOST" == "0.0.0.0" ]]; then
  echo "WARNING: bind 0.0.0.0 only on a trusted private LAN/VPN with firewall restrictions. Never port-forward this API publicly."
fi
exec "$PYTHON_BIN" -m uvicorn main:app --host "$HOST" --port "$PORT" --log-level info
