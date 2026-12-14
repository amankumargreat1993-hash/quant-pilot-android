#!/data/data/com.termux/files/usr/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -f .env ]; then cp .env.example .env; echo 'Created .env. Add your Kite API credentials with: nano .env'; fi
python -m uvicorn main:app --host 127.0.0.1 --port 8000
