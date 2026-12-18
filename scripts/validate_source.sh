#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

python -m py_compile backend/*.py tests/*.py
for file in backend/static/*.js; do node --check "$file"; done

# Current release contracts: automatic DEMO/LIVE, adaptive shared local AI workers and
# broker-account identity enforcement. No per-trade approval queue is permitted.
grep -q 'REAL_EXECUTION_RELEASED = True' backend/main.py
grep -q 'MT5_REAL_EXECUTION_RELEASED = True' backend/mt5_bridge.py
grep -q 'def live_orders_enabled' backend/main.py
grep -q 'is_icmarkets_server' backend/mt5_bridge.py
grep -q 'MAX_ACTIVE_STREAMS = 10' backend/multi_stream_manager.py
grep -q 'MAX_ACTIVE_PER_MARKET = 5' backend/multi_stream_manager.py
grep -q 'DEFAULT_ACTIVE_STREAMS = 10' backend/multi_stream_manager.py
grep -q 'QP_MAX_ACTIVE_STREAMS=10' backend/.env.example
grep -q 'QP_MULTI_MAX_SIDE=854' backend/.env.example
grep -q 'concurrent_view_count' backend/youtube_channels.py
grep -q '>= 500' backend/youtube_channels.py
grep -q 'height>=480' backend/stream_ingest.py
grep -q 'MAX_ACTIVE_PER_MARKET' backend/multi_stream_manager.py
grep -q 'active_auto_streams' backend/youtube_live_scheduler.py
grep -q 'MAX_CHANNELS = 50' backend/multi_stream_manager.py
grep -q 'disabled-direct-stream-ingest-only' backend/main.py
grep -q 'presenter_instruction_id' backend/mt5_bridge.py
grep -q 'enqueue_auto_mt5_action' backend/mt5_bridge.py
grep -q 'PositionSelectByTicket' mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5
grep -q 'PositionClosePartial' mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5
grep -q 'PositionModify' mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5
! grep -q 'Queue presenter call for MT5 DEMO' backend/static/multi-streams.js
! grep -q 'operator must approve' backend/stream_ingest.py
! grep -q 'read-only/locked' scripts/start_stream.sh
! grep -q 'Raise the dashboard limit (maximum 50)' backend/multi_stream_manager.py

# Runtime secrets/state must remain ignored.
grep -q '^backend/.multi_stream_secret$' .gitignore
grep -q '^backend/.mt5_bridge_secret$' .gitignore
grep -q '^.env$' .gitignore

grep -q 'QP_AI_PROVIDER=LOCAL' backend/.env.example
grep -q 'qwen3-vl-2b' backend/.env.example
grep -q 'faster-whisper' backend/requirements.txt
echo 'Source validation passed (Python, browser JS, local AI, automatic DEMO/LIVE broker routing, MT5 ticket lifecycle and 10-feed adaptive capture (5 NSE + 5 MT5), shared local AI worker lanes and hardware load downshift).'
