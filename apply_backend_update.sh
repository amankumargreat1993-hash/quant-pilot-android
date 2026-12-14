#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_INPUT="${1:-$PWD}"
if [[ ! -d "$TARGET_INPUT" ]]; then
  echo "ERROR: target folder not found: $TARGET_INPUT" >&2
  exit 2
fi
TARGET="$(cd "$TARGET_INPUT" && pwd)"
if [[ ! -f "$TARGET/main.py" || ! -d "$TARGET/static" ]]; then
  echo "ERROR: target must be the existing backend folder containing main.py and static/." >&2
  echo "Current target: $TARGET" >&2
  exit 2
fi
if [[ ! -f "$SOURCE_ROOT/backend/main.py" || ! -d "$SOURCE_ROOT/backend/static" ]]; then
  echo "ERROR: source backend files are missing beside this script." >&2
  exit 2
fi

STAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP="$TARGET/.qp_backup_v5_4_0_$STAMP"
mkdir -p "$BACKUP"
cp -f "$TARGET/main.py" "$BACKUP/main.py"
cp -a "$TARGET/static" "$BACKUP/static"

cp -f "$SOURCE_ROOT/backend/main.py" "$TARGET/main.py"
cp -f "$SOURCE_ROOT/backend/static/"* "$TARGET/static/"

# Deliberately do not replace backend/.env, SQLite data, broker tokens or local config.
echo "QUANT PILOT backend updated successfully."
echo "Target: $TARGET"
echo "Backup: $BACKUP"
echo "Preserved: .env, quant_pilot_demo.sqlite3, broker settings and other local files."
echo "Next: python -m py_compile main.py && node --check static/live-monitor.js && node --check static/app.js"
