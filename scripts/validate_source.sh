#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

python -m py_compile backend/*.py tests/*.py
for file in backend/static/*.js; do node --check "$file"; done

# Release/safety contracts. These checks deliberately test the current direct
# ingest and presenter-only workflow, not the retired Android screen-capture UI.
grep -q 'REAL_EXECUTION_RELEASED = False' backend/main.py
grep -q 'MT5_REAL_EXECUTION_RELEASED = False' backend/mt5_bridge.py
grep -q 'pattern="\^DEMO\$"' backend/main.py
grep -q 'source_instruction_id' backend/mt5_bridge.py
grep -q "p.status='VALIDATED'" backend/mt5_bridge.py
grep -q 'MAX_ACTIVE_STREAMS = 8' backend/multi_stream_manager.py
grep -q 'MAX_CHANNELS = 50' backend/multi_stream_manager.py
grep -q 'disabled-direct-stream-ingest-only' backend/main.py
grep -q 'presenter_instruction_id' backend/mt5_bridge.py
grep -q 'Queue presenter call for MT5 DEMO' backend/static/multi-streams.js
grep -q 'No trade sent yet' backend/static/multi-streams.js
! grep -q 'Raise the dashboard limit (maximum 50)' backend/multi_stream_manager.py

# Runtime secrets/state must remain ignored.
grep -q '^backend/.multi_stream_secret$' .gitignore
grep -q '^backend/.mt5_bridge_secret$' .gitignore
grep -q '^.env$' .gitignore

echo 'Source validation passed (Python, all browser JS, presenter authority, Demo lock and multi-stream limits).'
