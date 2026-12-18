"""Durable, deduplicated execution-fill alerts for the dashboard sound notifier.

Alerts are written only after a simulated paper fill or a broker/terminal-confirmed
fill. Submission/acceptance acknowledgements are deliberately not treated as fills.
"""
from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None



def channel_from_reason(reason: Any) -> str:
    match = re.search(r"CHANNEL:([^·]+)(?:·|$)", str(reason or ""), re.IGNORECASE)
    return match.group(1).strip() if match else ""

def ensure_execution_alerts(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE IF NOT EXISTS qp_execution_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_key TEXT NOT NULL UNIQUE,
            mode TEXT NOT NULL CHECK(mode IN ('DEMO','LIVE')),
            broker TEXT NOT NULL,
            event_type TEXT NOT NULL,
            channel_name TEXT NOT NULL DEFAULT '',
            symbol TEXT NOT NULL DEFAULT '',
            quantity REAL,
            fill_price REAL,
            order_id TEXT NOT NULL DEFAULT '',
            position_ref TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_qp_execution_alerts_created ON qp_execution_alerts(id, mode)"
    )


def record_execution_alert(
    connection: sqlite3.Connection,
    *,
    event_key: str,
    mode: str,
    broker: str,
    event_type: str,
    channel_name: str = "",
    symbol: str = "",
    quantity: Any = None,
    fill_price: Any = None,
    order_id: str = "",
    position_ref: str = "",
    source: str = "",
) -> bool:
    """Insert one confirmed execution alert; return False for a duplicate key."""
    normalized_mode = str(mode or "").strip().upper()
    if normalized_mode not in {"DEMO", "LIVE"}:
        raise ValueError("Execution alert mode must be DEMO or LIVE.")
    key = str(event_key or "").strip()
    if not key:
        raise ValueError("Execution alert requires a stable idempotency key.")
    ensure_execution_alerts(connection)
    cursor = connection.execute(
        """INSERT OR IGNORE INTO qp_execution_alerts
           (event_key,mode,broker,event_type,channel_name,symbol,quantity,fill_price,
            order_id,position_ref,source,created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            key, normalized_mode, str(broker or "UNKNOWN").upper(),
            str(event_type or "FILL").upper(), str(channel_name or ""),
            str(symbol or ""), _finite_or_none(quantity), _finite_or_none(fill_price),
            str(order_id or ""), str(position_ref or ""), str(source or ""), _now(),
        ),
    )
    return cursor.rowcount == 1


def read_execution_alerts(
    db_path: str | Path, *, after_id: int = 0, limit: int = 30, bootstrap: bool = False
) -> dict[str, Any]:
    """Return alerts after a cursor. Bootstrap returns the latest cursor without replay."""
    limit = max(1, min(int(limit), 100))
    connection = sqlite3.connect(str(db_path), timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        ensure_execution_alerts(connection)
        latest = int(connection.execute("SELECT COALESCE(MAX(id),0) FROM qp_execution_alerts").fetchone()[0])
        if bootstrap:
            rows = []
        else:
            rows = connection.execute(
                "SELECT * FROM qp_execution_alerts WHERE id>? ORDER BY id ASC LIMIT ?",
                (max(0, int(after_id)), limit),
            ).fetchall()
        return {"alerts": [dict(row) for row in rows], "latest_id": latest}
    finally:
        connection.close()
