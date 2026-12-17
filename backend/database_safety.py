"""Pre-migration SQLite backup and integrity verification helpers."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_COLUMNS: dict[str, set[str]] = {
    "trades": {"id", "status", "underlying", "symbol", "quantity", "entry", "stop_loss", "target",
               "broker", "lot_size", "original_quantity", "realised_pnl"},
    "account": {"id", "capital"},
    "broker_orders": {"id", "broker", "status"},
    "stream_observations": {"id", "session_id", "event_kind", "execution_json"},
    "stream_auto_demo": {"signal_key", "attempted_at", "status"},
    "trade_lifecycle_events": {"id", "trade_id", "instruction_id", "event_type"},
    "trade_exit_fills": {"id", "trade_id", "instruction_id", "quantity", "exit_price", "realised_pnl"},
    "presenter_instructions": {"id", "identity_key", "fingerprint", "session_id", "status", "payload_json"},
    "presenter_instruction_events": {"id", "instruction_id", "event_type", "details_json"},
    "mt5_signal_queue": {"id", "source_session_id", "presenter_instruction_id", "symbol", "status", "mode"},
    "mt5_bridge_status": {"id", "terminal_server", "account_mode", "last_seen"},
}


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()}


def _needs_migration(connection: sqlite3.Connection) -> bool:
    tables = {str(row[0]) for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()}
    if not tables:
        return False
    for table, required in REQUIRED_COLUMNS.items():
        if table not in tables or not required.issubset(_table_columns(connection, table)):
            return True
    return False


def _row_counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [str(row[0]) for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()]
    counts: dict[str, int] = {}
    for table in tables:
        # Table identifiers originate only from sqlite_master, and are quoted.
        counts[table] = int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    return counts


def verify_database_integrity(path: str | Path) -> None:
    db_path = Path(path)
    with closing(sqlite3.connect(db_path, timeout=20)) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed for {db_path.name}: {result[0] if result else 'no result'}")


def backup_database_before_migration(path: str | Path) -> Path | None:
    """Back up an existing database before schema changes; verify bytes logically."""
    db_path = Path(path)
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None

    with closing(sqlite3.connect(db_path, timeout=20)) as source:
        integrity = source.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Refusing schema migration: {db_path.name} failed SQLite integrity_check.")
        if not _needs_migration(source):
            return None
        expected_counts = _row_counts(source)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_path = db_path.with_name(f"{db_path.name}.pre-migration-{stamp}.bak")
        temporary = backup_path.with_suffix(backup_path.suffix + ".tmp")
        try:
            with closing(sqlite3.connect(temporary, timeout=20)) as destination:
                source.backup(destination)
                check = destination.execute("PRAGMA integrity_check").fetchone()
                actual_counts = _row_counts(destination)
                if not check or check[0] != "ok" or actual_counts != expected_counts:
                    raise RuntimeError("Pre-migration backup failed integrity or row-count verification.")
            temporary.chmod(0o600)
            temporary.replace(backup_path)
            return backup_path
        except Exception:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise
