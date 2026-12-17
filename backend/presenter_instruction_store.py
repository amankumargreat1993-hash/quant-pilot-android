"""Durable, duplicate-safe presenter instruction ledger.

This module stores command evidence and status only. It never calls a broker or
places a trade. Execution receipts are mandatory before EXECUTED is recorded.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "quant_pilot_demo.sqlite3"
STATUSES = {"RECEIVED", "VALIDATED", "EXECUTING", "EXECUTED", "REJECTED", "WAITING", "ERROR", "CANCELLED"}
_TRANSITIONS = {
    "RECEIVED": {"VALIDATED", "WAITING", "REJECTED", "CANCELLED"},
    "VALIDATED": {"EXECUTING", "WAITING", "REJECTED", "CANCELLED"},
    "EXECUTING": {"EXECUTED", "WAITING", "ERROR"},
    "WAITING": {"VALIDATED", "REJECTED", "CANCELLED"},
    "ERROR": {"WAITING"},
    "EXECUTED": set(), "REJECTED": set(), "CANCELLED": set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connect(db_path: str | Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=20000")
    try:
        yield con
    finally:
        con.close()


def init_store(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    with _connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute("""CREATE TABLE IF NOT EXISTS presenter_instructions (
                id TEXT PRIMARY KEY,
                identity_key TEXT NOT NULL UNIQUE,
                fingerprint TEXT NOT NULL,
                session_id TEXT NOT NULL,
                source_segment_id TEXT NOT NULL,
                source_timestamp TEXT NOT NULL,
                market_type TEXT NOT NULL,
                source_asset TEXT NOT NULL,
                command_type TEXT NOT NULL,
                command_confidence INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                transcript TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                reason TEXT,
                execution_receipt_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            con.execute("CREATE INDEX IF NOT EXISTS idx_presenter_session_created ON presenter_instructions(session_id, created_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_presenter_fingerprint_status ON presenter_instructions(fingerprint, status, created_at)")
            con.execute("""CREATE TABLE IF NOT EXISTS presenter_instruction_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instruction_id TEXT NOT NULL,
                old_status TEXT,
                new_status TEXT NOT NULL,
                event_type TEXT NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(instruction_id) REFERENCES presenter_instructions(id)
            )""")
            con.execute("CREATE INDEX IF NOT EXISTS idx_presenter_events_instruction ON presenter_instruction_events(instruction_id, id)")
            con.commit()
        except Exception:
            con.rollback()
            raise


def record_instruction(command: dict[str, Any], db_path: str | Path = DEFAULT_DB_PATH, duplicate_window_seconds: int = 120) -> dict[str, Any]:
    """Insert evidence atomically; suppress the same segment or recent execution fingerprint."""
    init_store(db_path)
    session_id = str(command.get("session_id") or "")
    segment_id = str(command.get("source_segment_id") or "")
    command_type = str(command.get("command_type") or "UNKNOWN")
    fingerprint = str(command.get("fingerprint") or "")
    identity_key = f"{session_id}:{segment_id}:{command_type}"
    status = str(command.get("status") or ("VALIDATED" if command.get("valid") else "WAITING"))
    if status not in STATUSES:
        status = "WAITING"
    now = _now()
    now_epoch = time.time()
    with _connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            prior = con.execute("SELECT * FROM presenter_instructions WHERE identity_key=?", (identity_key,)).fetchone()
            if prior:
                con.commit()
                return {"duplicate": True, "instruction": dict(prior)}
            if fingerprint:
                # Fingerprints intentionally exclude session/segment UUIDs. This
                # catches the same spoken command replayed after a worker or
                # Gemini reconnect, while the bounded time window permits a
                # genuinely new instruction later even when its parameters match.
                recent = con.execute("""SELECT * FROM presenter_instructions
                    WHERE market_type=? AND source_asset=? AND fingerprint=?
                    AND status IN ('VALIDATED','EXECUTING','EXECUTED')
                    AND created_at>=? ORDER BY created_at DESC LIMIT 1""",
                    (str(command.get("market_type") or ""), str(command.get("source_asset") or ""),
                     fingerprint, datetime.fromtimestamp(now_epoch - max(1, duplicate_window_seconds), timezone.utc).isoformat())).fetchone()
                if recent:
                    con.commit()
                    return {"duplicate": True, "semantic_duplicate": True, "instruction": dict(recent)}
            instruction_id = uuid.uuid4().hex
            payload = json.dumps(command, ensure_ascii=False, sort_keys=True)
            con.execute("""INSERT INTO presenter_instructions(
                id,identity_key,fingerprint,session_id,source_segment_id,source_timestamp,
                market_type,source_asset,command_type,command_confidence,status,transcript,
                payload_json,reason,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (instruction_id, identity_key, fingerprint, session_id, segment_id,
                 str(command.get("source_timestamp") or ""), str(command.get("market_type") or ""),
                 str(command.get("source_asset") or ""), command_type,
                 int(command.get("command_confidence") or 0), status,
                 str(command.get("transcript") or "")[:4000], payload,
                 str(command.get("reason") or "")[:500], now, now))
            con.execute("INSERT INTO presenter_instruction_events(instruction_id,old_status,new_status,event_type,details_json,created_at) VALUES(?,?,?,?,?,?)",
                        (instruction_id, None, status, "INGESTED", json.dumps({"reason": command.get("reason", "")}), now))
            row = con.execute("SELECT * FROM presenter_instructions WHERE id=?", (instruction_id,)).fetchone()
            con.commit()
            return {"duplicate": False, "instruction": dict(row)}
        except Exception:
            con.rollback()
            raise


def get_instruction(instruction_id: str, db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    init_store(db_path)
    with _connect(db_path) as con:
        row = con.execute("SELECT * FROM presenter_instructions WHERE id=?", (instruction_id,)).fetchone()
        return dict(row) if row else None


def list_instructions(db_path: str | Path = DEFAULT_DB_PATH, session_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    init_store(db_path)
    limit = max(1, min(200, int(limit)))
    with _connect(db_path) as con:
        if session_id:
            rows = con.execute("SELECT * FROM presenter_instructions WHERE session_id=? ORDER BY created_at DESC LIMIT ?", (session_id, limit)).fetchall()
        else:
            rows = con.execute("SELECT * FROM presenter_instructions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]


def transition_instruction(
    instruction_id: str,
    new_status: str,
    *,
    reason: str = "",
    execution_receipt: dict[str, Any] | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
    expected_statuses: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Perform an audited conditional transition; EXECUTED requires a receipt."""
    if new_status not in STATUSES:
        raise ValueError("Unknown presenter instruction status.")
    if new_status == "EXECUTED":
        if not isinstance(execution_receipt, dict) or not any(execution_receipt.get(k) for k in (
            "trade_id", "broker_order_id", "ticket", "deal_ticket", "pending_instruction_id"
        )):
            raise ValueError("EXECUTED requires a verified trade, order, ticket or cancellation receipt identifier.")
    with _connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            row = con.execute("SELECT * FROM presenter_instructions WHERE id=?", (instruction_id,)).fetchone()
            if not row:
                raise KeyError("Presenter instruction not found.")
            old_status = str(row["status"])
            if expected_statuses is not None and old_status not in expected_statuses:
                raise RuntimeError(f"Expected status {expected_statuses}; found {old_status}.")
            if new_status not in _TRANSITIONS.get(old_status, set()):
                raise RuntimeError(f"Invalid presenter instruction transition: {old_status} -> {new_status}.")
            receipt_json = json.dumps(execution_receipt, ensure_ascii=False, sort_keys=True) if execution_receipt else row["execution_receipt_json"]
            now = _now()
            con.execute("UPDATE presenter_instructions SET status=?,reason=?,execution_receipt_json=?,updated_at=? WHERE id=? AND status=?",
                        (new_status, str(reason)[:500], receipt_json, now, instruction_id, old_status))
            if con.execute("SELECT changes() AS n").fetchone()["n"] != 1:
                raise RuntimeError("Concurrent presenter instruction transition detected.")
            con.execute("INSERT INTO presenter_instruction_events(instruction_id,old_status,new_status,event_type,details_json,created_at) VALUES(?,?,?,?,?,?)",
                        (instruction_id, old_status, new_status, "STATUS_TRANSITION",
                         json.dumps({"reason": reason, "execution_receipt": execution_receipt}, ensure_ascii=False), now))
            updated = con.execute("SELECT * FROM presenter_instructions WHERE id=?", (instruction_id,)).fetchone()
            con.commit()
            return dict(updated)
        except Exception:
            con.rollback()
            raise


def claim_instruction(instruction_id: str, db_path: str | Path = DEFAULT_DB_PATH) -> bool:
    """Atomically reserve a validated instruction for exactly one executor."""
    try:
        transition_instruction(instruction_id, "EXECUTING", reason="Claimed by Demo executor.",
                               db_path=db_path, expected_statuses=("VALIDATED",))
        return True
    except (RuntimeError, KeyError):
        return False


def recover_interrupted_executions(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Move abandoned EXECUTING records to WAITING; never retry or fake a fill."""
    init_store(db_path)
    with _connect(db_path) as con:
        rows = con.execute("SELECT id FROM presenter_instructions WHERE status='EXECUTING'").fetchall()
    recovered = 0
    for row in rows:
        try:
            transition_instruction(row["id"], "WAITING", reason="Process restarted during execution; broker/paper receipt reconciliation is required before any retry.", db_path=db_path, expected_statuses=("EXECUTING",))
            recovered += 1
        except (KeyError, RuntimeError):
            pass
    return recovered


def latest_validated_for_session(session_id: str, db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Return the newest still-validated command for a stream, if any."""
    init_store(db_path)
    with _connect(db_path) as con:
        row = con.execute(
            "SELECT * FROM presenter_instructions WHERE session_id=? AND status='VALIDATED' ORDER BY created_at DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        return dict(row) if row else None
