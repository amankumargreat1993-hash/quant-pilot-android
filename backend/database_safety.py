"""Pre-migration SQLite backup and integrity verification helpers."""
from __future__ import annotations

import os
import sqlite3
import stat
import subprocess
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



def _is_windows() -> bool:
    return os.name == "nt"


def _windows_identity() -> str:
    """Return the current Windows principal in DOMAIN\\USER form."""
    completed = subprocess.run(
        ["whoami"], capture_output=True, text=True, check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    identity = (completed.stdout or "").strip()
    if completed.returncode != 0 or not identity or "\n" in identity or "\r" in identity:
        raise RuntimeError("Unable to resolve the current Windows account for private database-backup permissions.")
    return identity


def _windows_acl_output(path: Path) -> str:
    completed = subprocess.run(
        ["icacls", str(path)], capture_output=True, text=True, check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "icacls failed").strip()
        raise RuntimeError(f"Unable to verify private database-backup ACL: {detail}")
    return (completed.stdout or "") + "\n" + (completed.stderr or "")


def verify_private_backup_permissions(path: str | Path) -> bool:
    """Verify restrictive backup permissions using POSIX modes or Windows ACLs."""
    backup_path = Path(path)
    if not backup_path.exists():
        return False
    if not _is_windows():
        return stat.S_IMODE(backup_path.stat().st_mode) == 0o600

    identity = _windows_identity().casefold()
    acl = _windows_acl_output(backup_path).casefold()
    # A private backup must be accessible to its owner, SYSTEM and local
    # administrators only. Inherited broad-user grants are removed below.
    broad_principals = (
        "everyone", "authenticated users", "builtin\\users",
        "s-1-1-0", "s-1-5-11", "s-1-5-32-545",
    )
    return identity in acl and not any(principal in acl for principal in broad_principals)


def _apply_private_backup_permissions(path: Path) -> None:
    """Apply owner-only POSIX mode or a restrictive, non-inherited Windows DACL."""
    if not _is_windows():
        path.chmod(0o600)
        if not verify_private_backup_permissions(path):
            raise PermissionError(f"Could not apply private permissions to {path.name}.")
        return

    identity = _windows_identity()
    command = [
        "icacls", str(path), "/inheritance:r", "/grant:r",
        f"{identity}:(F)",
        "*S-1-5-18:(F)",
        "*S-1-5-32-544:(F)",
    ]
    completed = subprocess.run(
        command, capture_output=True, text=True, check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "icacls failed").strip()
        raise PermissionError(f"Could not secure database backup ACL: {detail}")
    if not verify_private_backup_permissions(path):
        raise PermissionError(f"Windows ACL verification failed for {path.name}; backup migration was stopped.")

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
            _apply_private_backup_permissions(temporary)
            temporary.replace(backup_path)
            if not verify_private_backup_permissions(backup_path):
                raise PermissionError(f"Private backup permission verification failed for {backup_path.name}.")
            return backup_path
        except Exception:
            for candidate in (temporary, backup_path):
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
