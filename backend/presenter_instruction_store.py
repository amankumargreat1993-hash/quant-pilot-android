"""Persistent, duplicate-safe presenter instruction ledger.

Storage and validation only. This module never executes trades or calls brokers.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATUSES = {
    "RECEIVED",
    "VALIDATED",
    "EXECUTED",
    "REJECTED",
    "WAITING",
}

TRANSITIONS = {
    "RECEIVED": {"VALIDATED", "REJECTED", "WAITING"},
    "VALIDATED": {"EXECUTED", "REJECTED", "WAITING"},
    "WAITING": {"VALIDATED", "REJECTED"},
    "EXECUTED": set(),
    "REJECTED": set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_instruction_store(db_path: str | Path) -> None:
    """Create the ledger table without modifying existing tables."""
    with sqlite3.connect(str(db_path), timeout=15) as conn:
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS presenter_instructions (
                event_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                transcript TEXT NOT NULL,
                command_type TEXT NOT NULL,
                instruction_json TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK(status IN (
                        'RECEIVED', 'VALIDATED', 'EXECUTED',
                        'REJECTED', 'WAITING'
                    )),
                result_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_presenter_instructions_session
            ON presenter_instructions(session_id, created_at)
        """)


def receive_instruction(
    db_path: str | Path,
    session_id: str,
    instruction: dict[str, Any],
) -> dict[str, Any]:
    """Atomically store an instruction or report its duplicate event ID."""
    if not isinstance(instruction, dict):
        raise ValueError("Instruction must be a dictionary.")

    event_id = str(instruction.get("event_id") or "").strip()
    transcript = str(instruction.get("transcript") or "").strip()
    command_type = str(instruction.get("command_type") or "").upper().strip()
    session_id = str(session_id or "").strip()

    if not event_id or len(event_id) > 200:
        raise ValueError("A valid event_id is required.")
    if not transcript:
        raise ValueError("Original transcript is required.")
    if not session_id or len(session_id) > 80:
        raise ValueError("A valid session_id is required.")
    if not command_type:
        raise ValueError("command_type is required.")

    payload = json.dumps(
        instruction,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    timestamp = _now()

    with sqlite3.connect(str(db_path), timeout=15) as conn:
        conn.execute("PRAGMA busy_timeout = 15000")
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO presenter_instructions (
                event_id, session_id, transcript, command_type,
                instruction_json, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'RECEIVED', ?, ?)
            """,
            (
                event_id,
                session_id,
                transcript,
                command_type,
                payload,
                timestamp,
                timestamp,
            ),
        )

        if cursor.rowcount == 1:
            return {
                "accepted": True,
                "duplicate": False,
                "event_id": event_id,
                "status": "RECEIVED",
            }

        existing = conn.execute(
            """
            SELECT event_id, session_id, status
            FROM presenter_instructions
            WHERE event_id = ?
            """,
            (event_id,),
        ).fetchone()

        if existing is None:
            raise RuntimeError("Instruction insert failed unexpectedly.")

        return {
            "accepted": False,
            "duplicate": True,
            "event_id": existing[0],
            "original_session_id": existing[1],
            "status": existing[2],
        }


def update_instruction_status(
    db_path: str | Path,
    event_id: str,
    new_status: str,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply an allowed status transition; never reopens terminal records."""
    event_id = str(event_id or "").strip()
    new_status = str(new_status or "").upper().strip()

    if new_status not in STATUSES:
        raise ValueError("Unknown instruction status.")

    result_json = (
        json.dumps(result, sort_keys=True, allow_nan=False)
        if result is not None else None
    )

    with sqlite3.connect(str(db_path), timeout=15) as conn:
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute(
            "SELECT status FROM presenter_instructions WHERE event_id = ?",
            (event_id,),
        ).fetchone()

        if row is None:
            raise KeyError("Unknown presenter event_id.")

        old_status = row[0]
        if new_status not in TRANSITIONS[old_status]:
            raise ValueError(
                f"Invalid status transition: {old_status} -> {new_status}"
            )

        conn.execute(
            """
            UPDATE presenter_instructions
            SET status = ?, result_json = ?, updated_at = ?
            WHERE event_id = ?
            """,
            (new_status, result_json, _now(), event_id),
        )

    return {
        "event_id": event_id,
        "previous_status": old_status,
        "status": new_status,
    }


def get_instruction(
    db_path: str | Path,
    event_id: str,
) -> dict[str, Any] | None:
    """Retrieve one ledger record for audit and testing."""
    with sqlite3.connect(str(db_path), timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM presenter_instructions WHERE event_id = ?",
            (event_id,),
        ).fetchone()

    if row is None:
        return None

    item = dict(row)
    item["instruction"] = json.loads(item.pop("instruction_json"))
    item["result"] = (
        json.loads(item.pop("result_json"))
        if item["result_json"] else None
    )
    return item
