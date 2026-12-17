"""IC Markets MT5 approval queue and authenticated terminal bridge.

Only manually approved DEMO signals are released to the EA. Real-money
execution is a hard lock in this version. The EA sends orders itself from the
IC Markets MT5 desktop/VPS terminal and reports the result here.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from multi_stream_manager import mt5_review_for_session
from presenter_instruction_store import (get_instruction, init_store as init_presenter_store, transition_instruction)

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "quant_pilot_demo.sqlite3"
TOKEN_PATH = ROOT / ".mt5_bridge_secret"
router = APIRouter(prefix="/api/mt5", tags=["ic-markets-mt5-bridge"])
MT5_REAL_EXECUTION_RELEASED = False


def is_icmarkets_server(server: str) -> bool:
    """Require the connected terminal server label to identify IC Markets."""
    return "icmarkets" in str(server or "").casefold()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _db():
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_mt5_bridge_db() -> None:
    with _db() as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS mt5_signal_queue (
            id TEXT PRIMARY KEY, source_session_id TEXT NOT NULL, channel_name TEXT NOT NULL,
            presenter_instruction_id TEXT, symbol TEXT NOT NULL, direction TEXT NOT NULL, entry REAL NOT NULL,
            stop_loss REAL NOT NULL, target REAL NOT NULL, confidence INTEGER NOT NULL,
            mode TEXT NOT NULL DEFAULT 'DEMO', status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, claimed_at REAL,
            claimed_by TEXT, result_json TEXT
        )""")
        queue_columns = {row[1] for row in connection.execute("PRAGMA table_info(mt5_signal_queue)").fetchall()}
        if "presenter_instruction_id" not in queue_columns:
            connection.execute("ALTER TABLE mt5_signal_queue ADD COLUMN presenter_instruction_id TEXT")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_mt5_queue_presenter_instruction ON mt5_signal_queue(presenter_instruction_id) WHERE presenter_instruction_id IS NOT NULL")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_mt5_signal_queue_status ON mt5_signal_queue(status, created_at)")
        connection.execute("""CREATE TABLE IF NOT EXISTS mt5_bridge_status (
            id INTEGER PRIMARY KEY CHECK(id=1), terminal_login TEXT, terminal_server TEXT,
            account_mode TEXT, symbol TEXT, last_seen REAL, last_result TEXT
        )""")
    init_presenter_store(DB_PATH)


def _bridge_token() -> str:
    configured = os.getenv("QP_MT5_BRIDGE_TOKEN", "").strip()
    if configured:
        return configured
    try:
        token = TOKEN_PATH.read_text(encoding="utf-8").strip()
        if len(token) >= 32:
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(40)
    try:
        TOKEN_PATH.write_text(token, encoding="utf-8")
        TOKEN_PATH.chmod(0o600)
    except OSError:
        return ""
    return token


def _check_bridge(request: Request) -> None:
    token = _bridge_token()
    supplied = request.headers.get("x-qp-mt5-token", "")
    if not token or not secrets.compare_digest(supplied, token):
        raise HTTPException(403, "IC Markets MT5 bridge token is missing or invalid. Set QP_MT5_BRIDGE_TOKEN in backend/.env and the EA inputs.")


def _signal_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys() if key != "result_json"} | {
        "result": json.loads(row["result_json"]) if row["result_json"] else None
    }


@router.get("/status")
def mt5_bridge_status():
    init_mt5_bridge_db()
    with _db() as connection:
        row = connection.execute("SELECT * FROM mt5_bridge_status WHERE id=1").fetchone()
        counts = connection.execute("SELECT status,COUNT(*) AS n FROM mt5_signal_queue GROUP BY status").fetchall()
    status = dict(row) if row else {}
    age = max(0.0, time.time() - float(status.get("last_seen") or 0)) if status.get("last_seen") else None
    server_verified = is_icmarkets_server(status.get("terminal_server", ""))
    demo_verified = str(status.get("account_mode") or "").upper() == "DEMO"
    return {"broker": "IC_MARKETS", "platform": "MT5", "bridge_connected": age is not None and age <= 20 and server_verified and demo_verified,
            "server_verified": server_verified, "demo_account_verified": demo_verified,
            "last_seen_age_seconds": round(age, 1) if age is not None else None,
            "terminal_login": status.get("terminal_login"), "terminal_server": status.get("terminal_server"),
            "account_mode": status.get("account_mode"), "symbol": status.get("symbol"),
            "real_execution_released": MT5_REAL_EXECUTION_RELEASED,
            "real_execution_note": "REAL MT5 execution is hard-locked. Only dashboard-approved DEMO signals are released to the EA.",
            "queue_counts": {item["status"]: item["n"] for item in counts}}


@router.get("/signals")
def mt5_signals():
    init_mt5_bridge_db()
    with _db() as connection:
        rows = connection.execute("SELECT * FROM mt5_signal_queue ORDER BY created_at DESC LIMIT 60").fetchall()
    return {"signals": [_signal_dict(row) for row in rows], "count": len(rows),
            "real_execution_released": MT5_REAL_EXECUTION_RELEASED}


@router.post("/signals")
async def create_mt5_signal(request: Request):
    """Create a Demo approval item from an explicit validated presenter ENTRY.

    AI review results are deliberately not an authorization source for this
    route. All tradable fields come from the persistent presenter instruction.
    """
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON MT5 presenter instruction reference.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object with the presenter instruction reference.")
    instruction_id = str(body.get("source_instruction_id") or "").strip()
    session_id = str(body.get("source_session_id") or "").strip()[:80]
    if not instruction_id or len(instruction_id) > 80 or len(session_id) < 8:
        raise HTTPException(422, "Exact presenter instruction ID and stream session are required.")
    instruction = get_instruction(instruction_id, DB_PATH)
    if not instruction:
        raise HTTPException(404, "Presenter instruction does not exist in the durable ledger.")
    if instruction.get("session_id") != session_id:
        raise HTTPException(409, "Presenter instruction does not belong to this stream session.")
    if (instruction.get("status") != "VALIDATED" or instruction.get("market_type") != "MT5" or
            instruction.get("command_type") != "ENTRY"):
        raise HTTPException(422, "Only a VALIDATED MT5 presenter ENTRY can enter the Demo approval queue.")
    try:
        command = json.loads(instruction.get("payload_json") or "{}")
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(422, "Stored presenter instruction payload is unreadable.")
    if (command.get("valid") is not True or command.get("status") != "VALIDATED" or
            command.get("command_type") != "ENTRY" or command.get("market_type") != "MT5"):
        raise HTTPException(422, "Presenter instruction failed the stored validation gate.")
    symbol = str(command.get("symbol") or "").strip().upper()
    expected_symbol = str(instruction.get("source_asset") or "").strip().upper()
    direction = str(command.get("direction") or "").strip().upper()
    if not symbol or len(symbol) > 24 or symbol != expected_symbol or direction not in {"BUY", "SELL"}:
        raise HTTPException(422, "Exact presenter symbol and BUY/SELL direction are required.")
    try:
        entry, stop, target = (float(command[key]) for key in ("entry_price", "stop_loss", "target"))
        confidence = max(0, min(100, int(instruction.get("command_confidence") or 0)))
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "Presenter instruction has incomplete numeric prices.")
    prices_finite = all(math.isfinite(value) and value > 0 for value in (entry, stop, target))
    valid_geometry = prices_finite and (stop < entry < target if direction == "BUY" else target < entry < stop)
    if not valid_geometry or confidence < 90:
        raise HTTPException(422, "Presenter entry geometry or extraction confidence is insufficient.")

    # Session metadata is used only for the display label; never for prices or
    # authorization. The presenter instruction is the sole source of trade data.
    source = mt5_review_for_session(session_id)
    channel_name = source["channel_name"] if source else "MT5 presenter stream"
    signal_id = uuid.uuid4().hex
    now = _now()
    with _db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        duplicate = connection.execute(
            "SELECT id,status FROM mt5_signal_queue WHERE presenter_instruction_id=? LIMIT 1",
            (instruction_id,),
        ).fetchone()
        if duplicate:
            return {"ok": True, "duplicate": True, "signal_id": duplicate["id"], "status": duplicate["status"]}
        connection.execute("""INSERT INTO mt5_signal_queue
            (id,source_session_id,channel_name,presenter_instruction_id,symbol,direction,entry,stop_loss,target,confidence,mode,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,'DEMO','PENDING_APPROVAL',?,?)""",
            (signal_id, session_id, channel_name, instruction_id, symbol, direction,
             entry, stop, target, confidence, now, now))
    return {"ok": True, "signal_id": signal_id, "status": "PENDING_APPROVAL", "mode": "DEMO",
            "presenter_instruction_id": instruction_id}


@router.post("/signals/{signal_id}/approve")
async def approve_mt5_signal(signal_id: str, request: Request):
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        body = {}
    mode = str(body.get("mode") or "DEMO").upper() if isinstance(body, dict) else "DEMO"
    if mode == "LIVE" and not MT5_REAL_EXECUTION_RELEASED:
        raise HTTPException(423, "REAL IC Markets execution is hard-locked. Complete terminal forward tests, partial-fill reconciliation and protective-exit verification before release.")
    if mode != "DEMO":
        raise HTTPException(422, "Only DEMO mode is available in this release.")
    with _db() as connection:
        cursor = connection.execute("UPDATE mt5_signal_queue SET mode='DEMO',status='APPROVED',updated_at=? WHERE id=? AND status='PENDING_APPROVAL'", (_now(), signal_id))
        if cursor.rowcount != 1:
            raise HTTPException(409, "Signal is not pending approval or does not exist.")
    return {"ok": True, "signal_id": signal_id, "status": "APPROVED", "mode": "DEMO"}


@router.post("/signals/{signal_id}/reject")
def reject_mt5_signal(signal_id: str):
    init_mt5_bridge_db()
    with _db() as connection:
        cursor = connection.execute("UPDATE mt5_signal_queue SET status='REJECTED',updated_at=? WHERE id=? AND status IN ('PENDING_APPROVAL','APPROVED')", (_now(), signal_id))
        if cursor.rowcount != 1:
            raise HTTPException(409, "Signal is not pending/releasable or does not exist.")
    return {"ok": True, "signal_id": signal_id, "status": "REJECTED"}


@router.get("/bridge/next.txt", response_class=PlainTextResponse)
def bridge_next(request: Request, symbol: str, account_mode: str = "DEMO", terminal_login: str = "", terminal_server: str = ""):
    _check_bridge(request)
    init_mt5_bridge_db()
    symbol = symbol.strip().upper()
    account_mode = account_mode.strip().upper()
    with _db() as connection:
        connection.execute("""INSERT INTO mt5_bridge_status(id,terminal_login,terminal_server,account_mode,symbol,last_seen)
            VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET terminal_login=excluded.terminal_login,
            terminal_server=excluded.terminal_server,account_mode=excluded.account_mode,symbol=excluded.symbol,last_seen=excluded.last_seen""",
            (terminal_login[:80], terminal_server[:120], account_mode[:12], symbol[:24], time.time()))
        if account_mode != "DEMO":
            return PlainTextResponse("LOCKED|REAL/CONTEST account detected. Only IC Markets DEMO account is accepted.", status_code=423)
        if not is_icmarkets_server(terminal_server):
            return PlainTextResponse("LOCKED|IC Markets server label not verified. Connect the IC Markets DEMO terminal.", status_code=423)
        if not symbol:
            return PlainTextResponse("EMPTY")
        # Recover a claim abandoned by an EA/terminal crash after a short lease.
        connection.execute("UPDATE mt5_signal_queue SET status='APPROVED',claimed_at=NULL,claimed_by=NULL,updated_at=? WHERE status='CLAIMED' AND claimed_at<?", (_now(), time.time() - 60))
        connection.execute("UPDATE mt5_signal_queue SET status='EXPIRED',updated_at=? WHERE status='APPROVED' AND created_at<?", (_now(), datetime.fromtimestamp(time.time() - 120, timezone.utc).isoformat()))
        row = connection.execute("""SELECT q.* FROM mt5_signal_queue q
            JOIN presenter_instructions p ON p.id=q.presenter_instruction_id
            WHERE q.status='APPROVED' AND q.mode='DEMO' AND q.symbol=? AND q.created_at>=?
              AND p.status='VALIDATED' AND p.market_type='MT5' AND p.command_type='ENTRY'
            ORDER BY q.created_at LIMIT 1""",
            (symbol, datetime.fromtimestamp(time.time() - 120, timezone.utc).isoformat())).fetchone()
        if not row:
            return PlainTextResponse("EMPTY")
        claim_owner = f"{terminal_login[:40]}@{terminal_server[:40]}"
        cursor = connection.execute("UPDATE mt5_signal_queue SET status='CLAIMED',claimed_at=?,claimed_by=?,updated_at=? WHERE id=? AND status='APPROVED'", (time.time(), claim_owner, _now(), row["id"]))
        if cursor.rowcount != 1:
            return PlainTextResponse("EMPTY")
        # Pipe-delimited, fixed fields avoid a JSON dependency in MQL5.
        return PlainTextResponse("|".join([row["id"], row["symbol"], row["direction"],
            f"{row['entry']:.10g}", f"{row['stop_loss']:.10g}", f"{row['target']:.10g}", row["mode"]]))


@router.post("/bridge/result")
async def bridge_result(request: Request):
    _check_bridge(request)
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected bridge result JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object for the bridge result.")
    signal_id = str(body.get("signal_id") or "")
    status = str(body.get("status") or "").upper()
    allowed = {"EXECUTED", "FAILED", "SKIPPED", "PLACED"}
    if status not in allowed:
        raise HTTPException(422, "Unknown MT5 bridge result status.")
    ticket = body.get("ticket") or body.get("deal_ticket") or body.get("order_ticket")
    if status == "EXECUTED" and not ticket:
        raise HTTPException(422, "EXECUTED requires a terminal ticket or deal receipt.")
    safe_result = {key: body.get(key) for key in ("status", "ticket", "order_ticket", "deal_ticket", "volume", "fill_price", "retcode", "message", "terminal_login", "terminal_server")}
    encoded = json.dumps(safe_result, ensure_ascii=False)
    with _db() as connection:
        row = connection.execute("""SELECT id,presenter_instruction_id,status,symbol FROM mt5_signal_queue
            WHERE id=? AND status IN ('CLAIMED','PLACED')""", (signal_id,)).fetchone()
        if not row:
            raise HTTPException(409, "Signal was not claimed, is already finalized, or does not exist.")
        current_status = str(row["status"])
        if current_status == "PLACED" and status == "PLACED":
            # Keep accepted-but-unfilled requests visible as PLACED; never call
            # them positions or release them to the EA a second time.
            connection.execute("UPDATE mt5_signal_queue SET result_json=?,updated_at=? WHERE id=? AND status='PLACED'",
                               (encoded, _now(), signal_id))
        else:
            connection.execute("UPDATE mt5_signal_queue SET status=?,result_json=?,updated_at=? WHERE id=? AND status IN ('CLAIMED','PLACED')",
                               ("EXECUTED" if status == "EXECUTED" else status, encoded, _now(), signal_id))
        connection.execute("UPDATE mt5_bridge_status SET last_result=? WHERE id=1", (status,))
        instruction_id = str(row["presenter_instruction_id"] or "")

    # Reflect terminal-confirmed state in the durable presenter ledger. A PLACED
    # request means in-progress, not filled. Final EXECUTED requires a ticket.
    if instruction_id:
        try:
            instruction = get_instruction(instruction_id, DB_PATH) or {}
            existing_status = str(instruction.get("status") or "")
            if status == "PLACED" and existing_status == "VALIDATED":
                transition_instruction(instruction_id, "EXECUTING",
                    reason="IC Markets terminal accepted the Demo order request; fill confirmation is pending.",
                    db_path=DB_PATH, expected_statuses=("VALIDATED",))
            elif status == "EXECUTED":
                if existing_status == "VALIDATED":
                    transition_instruction(instruction_id, "EXECUTING",
                        reason="IC Markets Demo position receipt received.", db_path=DB_PATH,
                        expected_statuses=("VALIDATED",))
                transition_instruction(instruction_id, "EXECUTED",
                    reason="IC Markets terminal reported a Demo execution receipt.",
                    execution_receipt={"ticket": str(ticket), "mode": "DEMO", "symbol": str(row["symbol"])},
                    db_path=DB_PATH, expected_statuses=("EXECUTING",))
            elif status in {"FAILED", "SKIPPED"} and existing_status in {"VALIDATED", "EXECUTING"}:
                transition_instruction(instruction_id, "WAITING",
                    reason=str(body.get("message") or f"MT5 terminal {status.lower()} the signal.")[:500],
                    db_path=DB_PATH, expected_statuses=(existing_status,))
        except HTTPException:
            raise
        except Exception:
            # Queue result is still saved; the discrepancy will remain visible
            # rather than being upgraded to an invented successful receipt.
            pass
    return {"ok": True, "signal_id": signal_id, "status": status}
