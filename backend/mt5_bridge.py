"""IC Markets MT5 automatic-entry and lifecycle bridge.

Presenter instructions are queued without per-trade approval. The terminal EA
executes only for a matching IC Markets account mode (DEMO or REAL) and reports
broker trade-server receipts. No passwords are sent through this bridge.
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
from execution_alerts import ensure_execution_alerts, record_execution_alert

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "quant_pilot_demo.sqlite3"
TOKEN_PATH = ROOT / ".mt5_bridge_secret"
router = APIRouter(prefix="/api/mt5", tags=["ic-markets-mt5-bridge"])
MT5_REAL_EXECUTION_RELEASED = True


def is_icmarkets_server(server: str) -> bool:
    """Require the connected terminal server label to identify IC Markets."""
    return "icmarkets" in str(server or "").casefold()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_entries_halted(connection: sqlite3.Connection | None = None) -> bool:
    """Read the persisted global emergency stop shared with the NSE backend."""
    own = connection is None
    con = connection or sqlite3.connect(DB_PATH, timeout=10)
    try:
        exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qp_app_settings'").fetchone()
        if not exists:
            return False
        row = con.execute("SELECT value FROM qp_app_settings WHERE key='trading_halted'").fetchone()
        return bool(row and str(row[0]).strip().lower() in {"1", "true", "yes", "on"})
    finally:
        if own:
            con.close()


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
        connection.execute("""CREATE TABLE IF NOT EXISTS mt5_action_queue (
            id TEXT PRIMARY KEY, source_session_id TEXT NOT NULL, presenter_instruction_id TEXT NOT NULL UNIQUE,
            ticket TEXT NOT NULL, symbol TEXT NOT NULL, action_type TEXT NOT NULL, value REAL NOT NULL DEFAULT 0,
            quantity REAL NOT NULL DEFAULT 0, mode TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'READY',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, claimed_at REAL, claimed_by TEXT, result_json TEXT
        )""")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_mt5_action_status ON mt5_action_queue(status,mode,symbol,created_at)")
        connection.execute("""CREATE TABLE IF NOT EXISTS mt5_position_registry (
            ticket TEXT PRIMARY KEY, source_session_id TEXT NOT NULL, channel_name TEXT NOT NULL,
            presenter_instruction_id TEXT NOT NULL, symbol TEXT NOT NULL, direction TEXT NOT NULL,
            mode TEXT NOT NULL, volume REAL NOT NULL, entry_price REAL NOT NULL,
            stop_loss REAL NOT NULL, target REAL NOT NULL, status TEXT NOT NULL,
            updated_at TEXT NOT NULL, result_json TEXT, current_price REAL NOT NULL DEFAULT 0,
            floating_pnl REAL NOT NULL DEFAULT 0
        )""")
        registry_columns = {row[1] for row in connection.execute("PRAGMA table_info(mt5_position_registry)").fetchall()}
        if "current_price" not in registry_columns:
            connection.execute("ALTER TABLE mt5_position_registry ADD COLUMN current_price REAL NOT NULL DEFAULT 0")
        if "floating_pnl" not in registry_columns:
            connection.execute("ALTER TABLE mt5_position_registry ADD COLUMN floating_pnl REAL NOT NULL DEFAULT 0")
        connection.execute("""CREATE TABLE IF NOT EXISTS mt5_bridge_status (
            id INTEGER PRIMARY KEY CHECK(id=1), terminal_login TEXT, terminal_server TEXT,
            account_mode TEXT, symbol TEXT, last_seen REAL, last_result TEXT
        )""")
        ensure_execution_alerts(connection)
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
    account_mode = str(status.get("account_mode") or "").upper()
    account_verified = account_mode in {"DEMO", "REAL"}
    return {"broker": "IC_MARKETS", "platform": "MT5", "bridge_connected": age is not None and age <= 20 and server_verified and account_verified,
            "server_verified": server_verified, "demo_account_verified": account_mode == "DEMO",
            "real_account_connected": account_mode == "REAL",
            "last_seen_age_seconds": round(age, 1) if age is not None else None,
            "terminal_login": status.get("terminal_login"), "terminal_server": status.get("terminal_server"),
            "account_mode": status.get("account_mode"), "symbol": status.get("symbol"),
            "real_execution_released": MT5_REAL_EXECUTION_RELEASED,
            "automatic_execution": True, "manual_approval_required": False,
            "execution_note": "Validated presenter entries and lifecycle commands are released automatically to an IC Markets terminal reporting the matching DEMO/REAL account mode.",
            "queue_counts": {item["status"]: item["n"] for item in counts}}


@router.get("/signals")
def mt5_signals():
    init_mt5_bridge_db()
    with _db() as connection:
        rows = connection.execute("SELECT * FROM mt5_signal_queue ORDER BY created_at DESC LIMIT 60").fetchall()
    with _db() as connection:
        actions = connection.execute("SELECT * FROM mt5_action_queue ORDER BY created_at DESC LIMIT 60").fetchall()
        positions = connection.execute("SELECT * FROM mt5_position_registry ORDER BY updated_at DESC LIMIT 60").fetchall()
    return {"signals": [_signal_dict(row) for row in rows], "actions": [dict(row) for row in actions],
            "positions": [dict(row) for row in positions], "count": len(rows),
            "real_execution_released": MT5_REAL_EXECUTION_RELEASED,
            "automatic_execution": True, "manual_approval_required": False}


def enqueue_auto_mt5_entry(*, instruction_id: str, session_id: str, mode: str) -> dict[str, Any]:
    """Persist one already-validated MT5 presenter entry for automatic terminal execution."""
    init_mt5_bridge_db()
    mode = str(mode or "DEMO").upper()
    if mode not in {"DEMO", "LIVE"}:
        raise ValueError("MT5 execution mode must be DEMO or LIVE.")
    instruction = get_instruction(instruction_id, DB_PATH)
    if not instruction or instruction.get("session_id") != session_id:
        raise ValueError("MT5 presenter instruction/session mismatch.")
    if instruction.get("status") != "VALIDATED" or instruction.get("market_type") != "MT5" or instruction.get("command_type") != "ENTRY":
        raise ValueError("Only an exact VALIDATED MT5 ENTRY can be queued.")
    command = json.loads(instruction.get("payload_json") or "{}")
    if command.get("valid") is not True or command.get("status") != "VALIDATED":
        raise ValueError("Stored MT5 instruction did not pass validation.")
    symbol = str(command.get("symbol") or "").strip().upper()
    expected = str(instruction.get("source_asset") or "").strip().upper()
    direction = str(command.get("direction") or "").strip().upper()
    entry, stop, target = (float(command[key]) for key in ("entry_price", "stop_loss", "target"))
    if not symbol or symbol != expected or direction not in {"BUY", "SELL"}:
        raise ValueError("Exact IC Markets Market Watch symbol and direction are required.")
    geometry = stop < entry < target if direction == "BUY" else target < entry < stop
    if not geometry:
        raise ValueError("MT5 entry SL/entry/target geometry is invalid.")
    source = mt5_review_for_session(session_id)
    channel_name = source["channel_name"] if source else "MT5 presenter stream"
    now = _now()
    signal_id = uuid.uuid4().hex
    with _db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        duplicate = connection.execute("SELECT id,status,mode FROM mt5_signal_queue WHERE presenter_instruction_id=?", (instruction_id,)).fetchone()
        if duplicate:
            return {"ok": True, "duplicate": True, "signal_id": duplicate["id"], "status": duplicate["status"], "mode": duplicate["mode"]}
        connection.execute("""INSERT INTO mt5_signal_queue
            (id,source_session_id,channel_name,presenter_instruction_id,symbol,direction,entry,stop_loss,target,confidence,mode,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,'READY',?,?)""",
            (signal_id, session_id, channel_name, instruction_id, symbol, direction,
             entry, stop, target, int(instruction.get("command_confidence") or 0), mode, now, now))
    return {"ok": True, "signal_id": signal_id, "status": "READY", "mode": mode,
            "manual_approval_required": False, "presenter_instruction_id": instruction_id}


def find_mt5_position_for_stream(session_id: str, symbol: str, mode: str) -> list[dict[str, Any]]:
    init_mt5_bridge_db()
    with _db() as connection:
        rows = connection.execute("""SELECT * FROM mt5_position_registry WHERE source_session_id=? AND symbol=?
            AND mode=? AND status='OPEN' ORDER BY updated_at DESC""", (session_id, symbol.upper(), mode.upper())).fetchall()
    return [dict(row) for row in rows]


def enqueue_auto_mt5_action(*, instruction_id: str, session_id: str, ticket: str,
                            symbol: str, mode: str, action_type: str,
                            value: float = 0.0, quantity: float = 0.0) -> dict[str, Any]:
    init_mt5_bridge_db()
    action_type = action_type.upper()
    if action_type not in {"MODIFY_SL", "MODIFY_TARGET", "PARTIAL_EXIT", "FULL_EXIT"}:
        raise ValueError("Unsupported MT5 automatic lifecycle action.")
    now = _now()
    action_id = uuid.uuid4().hex
    with _db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        duplicate = connection.execute("SELECT id,status FROM mt5_action_queue WHERE presenter_instruction_id=?", (instruction_id,)).fetchone()
        if duplicate:
            return {"ok": True, "duplicate": True, "action_id": duplicate["id"], "status": duplicate["status"]}
        position = connection.execute("""SELECT * FROM mt5_position_registry WHERE ticket=? AND source_session_id=?
            AND symbol=? AND mode=? AND status='OPEN'""", (str(ticket), session_id, symbol.upper(), mode.upper())).fetchone()
        if not position:
            raise ValueError("Exact open MT5 position ticket was not found for this stream/mode.")
        connection.execute("""INSERT INTO mt5_action_queue
            (id,source_session_id,presenter_instruction_id,ticket,symbol,action_type,value,quantity,mode,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,'READY',?,?)""",
            (action_id, session_id, instruction_id, str(ticket), symbol.upper(), action_type,
             float(value or 0), float(quantity or 0), mode.upper(), now, now))
    return {"ok": True, "action_id": action_id, "status": "READY", "mode": mode.upper(),
            "manual_approval_required": False, "ticket": str(ticket)}


@router.post("/signals")
async def create_mt5_signal(request: Request):
    """Queue a validated presenter entry for unattended matching-mode execution."""
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON MT5 presenter instruction reference.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object with the presenter instruction reference.")
    instruction_id = str(body.get("source_instruction_id") or "").strip()
    session_id = str(body.get("source_session_id") or "").strip()[:80]
    mode = str(body.get("mode") or "DEMO").strip().upper()
    if mode not in {"DEMO", "LIVE"}:
        raise HTTPException(422, "Execution mode must be DEMO or LIVE.")
    if not instruction_id or len(instruction_id) > 80 or len(session_id) < 8:
        raise HTTPException(422, "Exact presenter instruction ID and stream session are required.")
    try:
        result = enqueue_auto_mt5_entry(instruction_id=instruction_id, session_id=session_id, mode=mode)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return result


@router.post("/signals/{signal_id}/approve")
async def approve_mt5_signal(signal_id: str, request: Request):
    """Compatibility endpoint: approval is no longer part of the automatic flow."""
    raise HTTPException(410, "Per-trade manual approval has been removed. Start the detected livestream; validated instructions are queued automatically.")


@router.post("/signals/{signal_id}/reject")
def reject_mt5_signal(signal_id: str):
    init_mt5_bridge_db()
    with _db() as connection:
        cursor = connection.execute("UPDATE mt5_signal_queue SET status='REJECTED',updated_at=? WHERE id=? AND status IN ('PENDING_APPROVAL','APPROVED','READY')", (_now(), signal_id))
        if cursor.rowcount != 1:
            raise HTTPException(409, "Signal is not pending/releasable or does not exist.")
    return {"ok": True, "signal_id": signal_id, "status": "REJECTED"}


@router.get("/bridge/next.txt", response_class=PlainTextResponse)
def bridge_next(request: Request, symbol: str, account_mode: str = "DEMO", terminal_login: str = "", terminal_server: str = ""):
    _check_bridge(request)
    init_mt5_bridge_db()
    symbol = symbol.strip().upper()
    account_mode = account_mode.strip().upper()
    mode = {"DEMO": "DEMO", "REAL": "LIVE"}.get(account_mode)
    with _db() as connection:
        connection.execute("""INSERT INTO mt5_bridge_status(id,terminal_login,terminal_server,account_mode,symbol,last_seen)
            VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET terminal_login=excluded.terminal_login,
            terminal_server=excluded.terminal_server,account_mode=excluded.account_mode,symbol=excluded.symbol,last_seen=excluded.last_seen""",
            (terminal_login[:80], terminal_server[:120], account_mode[:12], symbol[:24], time.time()))
        if not mode:
            return PlainTextResponse("LOCKED|Unknown/contest MT5 account mode is not accepted.", status_code=423)
        if not is_icmarkets_server(terminal_server):
            return PlainTextResponse("LOCKED|IC Markets server label not verified.", status_code=423)
        if not symbol:
            return PlainTextResponse("EMPTY")
        # Never replay an old unclaimed decision; expired entry/action requests fail closed.
        cutoff = datetime.fromtimestamp(time.time() - 120, timezone.utc).isoformat()
        connection.execute("UPDATE mt5_signal_queue SET status='EXPIRED',updated_at=? WHERE status='READY' AND created_at<?", (_now(), cutoff))
        connection.execute("UPDATE mt5_action_queue SET status='EXPIRED',updated_at=? WHERE status='READY' AND created_at<?", (_now(), cutoff))
        connection.execute("UPDATE mt5_signal_queue SET status='READY',claimed_at=NULL,claimed_by=NULL,updated_at=? WHERE status='CLAIMED' AND claimed_at<?", (_now(), time.time() - 60))
        connection.execute("UPDATE mt5_action_queue SET status='READY',claimed_at=NULL,claimed_by=NULL,updated_at=? WHERE status='CLAIMED' AND claimed_at<?", (_now(), time.time() - 60))
        claim_owner = f"{terminal_login[:40]}@{terminal_server[:40]}"
        # Lifecycle commands take precedence over new entries for the same symbol.
        action = connection.execute("SELECT * FROM mt5_action_queue WHERE status='READY' AND mode=? AND symbol=? ORDER BY created_at LIMIT 1", (mode, symbol)).fetchone()
        if action:
            cursor = connection.execute("UPDATE mt5_action_queue SET status='CLAIMED',claimed_at=?,claimed_by=?,updated_at=? WHERE id=? AND status='READY'", (time.time(), claim_owner, _now(), action["id"]))
            if cursor.rowcount != 1:
                return PlainTextResponse("EMPTY")
            return PlainTextResponse("|".join(["ACTION", action["id"], action["action_type"], action["symbol"],
                f"{action['value']:.10g}", f"{action['quantity']:.10g}", str(action["ticket"]), mode]))
        # Emergency stop blocks fresh entries on MT5 too, but never blocks
        # queued SL/TP changes, partial exits or full exits above.
        if _new_entries_halted(connection):
            return PlainTextResponse("EMPTY")
        row = connection.execute("""SELECT q.* FROM mt5_signal_queue q
            JOIN presenter_instructions p ON p.id=q.presenter_instruction_id
            WHERE q.status='READY' AND q.mode=? AND q.symbol=? AND q.created_at>=?
              AND p.status='VALIDATED' AND p.market_type='MT5' AND p.command_type='ENTRY'
            ORDER BY q.created_at LIMIT 1""", (mode, symbol, cutoff)).fetchone()
        if not row:
            return PlainTextResponse("EMPTY")
        cursor = connection.execute("UPDATE mt5_signal_queue SET status='CLAIMED',claimed_at=?,claimed_by=?,updated_at=? WHERE id=? AND status='READY'", (time.time(), claim_owner, _now(), row["id"]))
        if cursor.rowcount != 1:
            return PlainTextResponse("EMPTY")
        return PlainTextResponse("|".join(["ENTRY", row["id"], row["symbol"], row["direction"],
            f"{row['entry']:.10g}", f"{row['stop_loss']:.10g}", f"{row['target']:.10g}", mode]))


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
    terminal_server = str(body.get("terminal_server") or "")
    terminal_mode = str(body.get("account_mode") or "").upper()
    if not is_icmarkets_server(terminal_server):
        raise HTTPException(403, "A verified IC Markets terminal server is required for bridge results.")
    if terminal_mode not in {"DEMO", "REAL"}:
        raise HTTPException(422, "Exact terminal account mode is required for bridge results.")
    if status == "EXECUTED" and not ticket:
        raise HTTPException(422, "EXECUTED requires a terminal position ticket.")
    safe_result = {key: body.get(key) for key in ("status", "ticket", "order_ticket", "deal_ticket", "volume", "fill_price", "retcode", "message", "terminal_login", "terminal_server", "account_mode")}
    encoded = json.dumps(safe_result, ensure_ascii=False)
    with _db() as connection:
        row = connection.execute("""SELECT id,presenter_instruction_id,status,symbol,source_session_id,channel_name,direction,mode,entry,stop_loss,target
            FROM mt5_signal_queue WHERE id=? AND status IN ('CLAIMED','PLACED')""", (signal_id,)).fetchone()
        if not row:
            raise HTTPException(409, "Signal was not claimed, is already finalized, or does not exist.")
        expected_mode = "DEMO" if terminal_mode == "DEMO" else "LIVE"
        if str(row["mode"]) != expected_mode:
            raise HTTPException(409, "Terminal account mode does not match the queued execution mode.")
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
        if status == "EXECUTED":
            connection.execute("""INSERT INTO mt5_position_registry
                (ticket,source_session_id,channel_name,presenter_instruction_id,symbol,direction,mode,volume,entry_price,stop_loss,target,status,updated_at,result_json)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,'OPEN',?,?)
                ON CONFLICT(ticket) DO UPDATE SET volume=excluded.volume,entry_price=excluded.entry_price,
                stop_loss=excluded.stop_loss,target=excluded.target,status='OPEN',updated_at=excluded.updated_at,result_json=excluded.result_json""",
                (str(ticket), row["source_session_id"], row["channel_name"], instruction_id, row["symbol"],
                 row["direction"], row["mode"], float(body.get("volume") or 0), float(body.get("fill_price") or row["entry"]),
                 float(row["stop_loss"]), float(row["target"]), _now(), encoded))
            record_execution_alert(
                connection, event_key=f"mt5:entry:{expected_mode}:{ticket}:{signal_id}",
                mode=expected_mode, broker="ICMARKETS_MT5", event_type="ENTRY_FILL",
                channel_name=str(row["channel_name"] or ""), symbol=str(row["symbol"]),
                quantity=body.get("volume"), fill_price=body.get("fill_price") or row["entry"],
                order_id=str(body.get("order_ticket") or ticket), position_ref=str(ticket),
                source="ICMARKETS_MT5_TERMINAL",
            )

    # Reflect terminal-confirmed state in the durable presenter ledger. A PLACED
    # request means in-progress, not filled. Final EXECUTED requires a ticket.
    if instruction_id:
        try:
            instruction = get_instruction(instruction_id, DB_PATH) or {}
            existing_status = str(instruction.get("status") or "")
            if status == "PLACED" and existing_status == "VALIDATED":
                transition_instruction(instruction_id, "EXECUTING",
                    reason=f"IC Markets {terminal_mode} terminal accepted the order request; fill confirmation is pending.",
                    db_path=DB_PATH, expected_statuses=("VALIDATED",))
            elif status == "EXECUTED":
                if existing_status == "VALIDATED":
                    transition_instruction(instruction_id, "EXECUTING",
                        reason=f"IC Markets {terminal_mode} terminal confirmed an automatic position fill.", db_path=DB_PATH,
                        expected_statuses=("VALIDATED",))
                transition_instruction(instruction_id, "EXECUTED",
                    reason="IC Markets terminal confirmed position and protective SL/TP.",
                    execution_receipt={"ticket": str(ticket), "mode": str(row["mode"]), "symbol": str(row["symbol"])},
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


@router.post("/bridge/position")
async def bridge_position_snapshot(request: Request):
    _check_bridge(request)
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected MT5 position snapshot JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected JSON position snapshot object.")
    ticket = str(body.get("ticket") or "")
    signal_id = str(body.get("signal_id") or "")
    symbol = str(body.get("symbol") or "").strip().upper()
    account_mode = str(body.get("account_mode") or "").upper()
    mode = {"DEMO": "DEMO", "REAL": "LIVE"}.get(account_mode)
    terminal_server = str(body.get("terminal_server") or "")
    if not ticket or not signal_id or not symbol or not mode or not is_icmarkets_server(terminal_server):
        raise HTTPException(422, "Exact ticket, signal ID, IC Markets server and DEMO/REAL account mode are required.")
    with _db() as connection:
        queue = connection.execute("SELECT * FROM mt5_signal_queue WHERE id=? AND symbol=? AND mode=?", (signal_id, symbol, mode)).fetchone()
        if not queue:
            raise HTTPException(404, "Position snapshot does not match a recorded presenter entry.")
        if str(body.get("direction") or "").upper() != str(queue["direction"]).upper():
            raise HTTPException(409, "Position direction does not match its original presenter entry.")
        safe = {key: body.get(key) for key in ("ticket", "signal_id", "symbol", "direction", "volume", "entry_price", "stop_loss", "target", "current_price", "floating_pnl", "account_mode", "terminal_login", "terminal_server")}
        encoded = json.dumps(safe, ensure_ascii=False)
        prior_position = connection.execute("SELECT * FROM mt5_position_registry WHERE ticket=? AND mode=?", (ticket, mode)).fetchone()
        new_volume = max(0.0, float(body.get("volume") or 0))
        if prior_position and str(prior_position["status"]).upper() == "OPEN":
            old_volume = max(0.0, float(prior_position["volume"] or 0))
            if old_volume - new_volume > 1e-8 and new_volume > 1e-8:
                record_execution_alert(
                    connection,
                    event_key=f"mt5:volume-partial:{mode}:{ticket}:{old_volume:.8f}:{new_volume:.8f}",
                    mode=mode, broker="ICMARKETS_MT5", event_type="PARTIAL_EXIT_FILL",
                    channel_name=str(prior_position["channel_name"] or queue["channel_name"] or ""),
                    symbol=symbol, quantity=old_volume-new_volume,
                    fill_price=body.get("current_price"), order_id=str(ticket),
                    position_ref=ticket, source="ICMARKETS_MT5_POSITION_SNAPSHOT",
                )
        connection.execute("""INSERT INTO mt5_position_registry
            (ticket,source_session_id,channel_name,presenter_instruction_id,symbol,direction,mode,volume,entry_price,stop_loss,target,status,updated_at,result_json,current_price,floating_pnl)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,'OPEN',?,?,?,?)
            ON CONFLICT(ticket) DO UPDATE SET volume=excluded.volume,entry_price=excluded.entry_price,
            stop_loss=excluded.stop_loss,target=excluded.target,status='OPEN',updated_at=excluded.updated_at,
            result_json=excluded.result_json,current_price=excluded.current_price,floating_pnl=excluded.floating_pnl""",
            (ticket, queue["source_session_id"], queue["channel_name"], queue["presenter_instruction_id"], symbol,
             queue["direction"], mode, new_volume, float(body.get("entry_price") or queue["entry"]),
             float(body.get("stop_loss") or 0), float(body.get("target") or 0), _now(), encoded,
             float(body.get("current_price") or 0), float(body.get("floating_pnl") or 0)))
        connection.execute("UPDATE mt5_bridge_status SET last_result='POSITION_HEARTBEAT' WHERE id=1")
    return {"ok": True, "ticket": ticket, "status": "OPEN"}


@router.post("/bridge/position-closed")
async def bridge_position_closed(request: Request):
    _check_bridge(request)
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected MT5 close notification JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected JSON close notification object.")
    ticket = str(body.get("ticket") or "")
    mode = {"DEMO": "DEMO", "REAL": "LIVE"}.get(str(body.get("account_mode") or "").upper())
    server = str(body.get("terminal_server") or "")
    if not ticket or not mode or not is_icmarkets_server(server):
        raise HTTPException(422, "Ticket, IC Markets server and DEMO/REAL account mode are required.")
    remaining = max(0.0, float(body.get("remaining_volume") or 0))
    status = "OPEN" if remaining > 0 else "CLOSED"
    with _db() as connection:
        previous = connection.execute("SELECT * FROM mt5_position_registry WHERE ticket=? AND mode=?", (ticket, mode)).fetchone()
        cursor = connection.execute("""UPDATE mt5_position_registry SET volume=?,status=?,updated_at=?,
            current_price=?,floating_pnl=?,result_json=? WHERE ticket=? AND mode=?""",
            (remaining, status, _now(), float(body.get("exit_price") or body.get("current_price") or 0),
             float(body.get("floating_pnl") or 0), json.dumps(body, ensure_ascii=False), ticket, mode))
        if cursor.rowcount != 1:
            raise HTTPException(404, "MT5 position ticket is not present in the automatic position journal.")
        if previous and str(previous["status"]).upper() == "OPEN" and remaining <= 1e-8 and float(previous["volume"] or 0) > 0:
            record_execution_alert(
                connection, event_key=f"mt5:position-close:{mode}:{ticket}:{previous['updated_at']}",
                mode=mode, broker="ICMARKETS_MT5", event_type="FULL_EXIT_FILL",
                channel_name=str(previous["channel_name"] or ""), symbol=str(previous["symbol"] or ""),
                quantity=float(previous["volume"] or 0),
                fill_price=body.get("exit_price") or body.get("current_price"),
                order_id=str(body.get("deal_ticket") or ticket), position_ref=ticket,
                source="ICMARKETS_MT5_TERMINAL_CLOSE",
            )
    return {"ok": True, "ticket": ticket, "status": status}


@router.post("/bridge/action-result")
async def bridge_action_result(request: Request):
    _check_bridge(request)
    init_mt5_bridge_db()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected action result JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected JSON action result object.")
    action_id = str(body.get("action_id") or "")
    status = str(body.get("status") or "").upper()
    terminal_server = str(body.get("terminal_server") or "")
    terminal_mode = str(body.get("account_mode") or "").upper()
    if status not in {"EXECUTED", "FAILED", "SKIPPED"}:
        raise HTTPException(422, "Unknown MT5 action result status.")
    if not is_icmarkets_server(terminal_server) or terminal_mode not in {"DEMO", "REAL"}:
        raise HTTPException(403, "A verified IC Markets terminal and account mode are required for action results.")
    with _db() as connection:
        row = connection.execute("SELECT * FROM mt5_action_queue WHERE id=? AND status='CLAIMED'", (action_id,)).fetchone()
        if not row:
            raise HTTPException(409, "MT5 action was not claimed or already finalized.")
        expected_mode = "DEMO" if terminal_mode == "DEMO" else "LIVE"
        if str(row["mode"]) != expected_mode or str(row["ticket"]) != str(body.get("ticket") or ""):
            raise HTTPException(409, "MT5 action ticket/account mode does not match the claimed action.")
        result = {key: body.get(key) for key in ("status", "retcode", "message", "ticket", "volume", "closed_volume", "stop_loss", "target", "terminal_login", "terminal_server", "account_mode")}
        encoded = json.dumps(result, ensure_ascii=False)
        connection.execute("UPDATE mt5_action_queue SET status=?,result_json=?,updated_at=? WHERE id=? AND status='CLAIMED'", (status, encoded, _now(), action_id))
        if status == "EXECUTED":
            position_meta = connection.execute("SELECT * FROM mt5_position_registry WHERE ticket=?", (row["ticket"],)).fetchone()
            if row["action_type"] == "FULL_EXIT":
                connection.execute("UPDATE mt5_position_registry SET status='CLOSED',volume=0,updated_at=?,result_json=? WHERE ticket=?", (_now(), encoded, row["ticket"]))
                record_execution_alert(
                    connection, event_key=f"mt5:action:{action_id}", mode=expected_mode,
                    broker="ICMARKETS_MT5", event_type="FULL_EXIT_FILL",
                    channel_name=str(position_meta["channel_name"] if position_meta else ""),
                    symbol=str(row["symbol"]), quantity=body.get("closed_volume") or body.get("volume") or row["quantity"],
                    fill_price=body.get("fill_price"), order_id=action_id, position_ref=str(row["ticket"]),
                    source="ICMARKETS_MT5_ACTION",
                )
            elif row["action_type"] == "PARTIAL_EXIT":
                connection.execute("UPDATE mt5_position_registry SET volume=MAX(0,volume-?),updated_at=?,result_json=? WHERE ticket=?", (float(body.get("closed_volume") or row["quantity"]), _now(), encoded, row["ticket"]))
                record_execution_alert(
                    connection, event_key=f"mt5:action:{action_id}", mode=expected_mode,
                    broker="ICMARKETS_MT5", event_type="PARTIAL_EXIT_FILL",
                    channel_name=str(position_meta["channel_name"] if position_meta else ""),
                    symbol=str(row["symbol"]), quantity=body.get("closed_volume") or row["quantity"],
                    fill_price=body.get("fill_price"), order_id=action_id, position_ref=str(row["ticket"]),
                    source="ICMARKETS_MT5_ACTION",
                )
            elif row["action_type"] == "MODIFY_SL":
                connection.execute("UPDATE mt5_position_registry SET stop_loss=?,updated_at=?,result_json=? WHERE ticket=?", (float(body.get("stop_loss") or row["value"]), _now(), encoded, row["ticket"]))
            elif row["action_type"] == "MODIFY_TARGET":
                connection.execute("UPDATE mt5_position_registry SET target=?,updated_at=?,result_json=? WHERE ticket=?", (float(body.get("target") or row["value"]), _now(), encoded, row["ticket"]))
        instruction_id = str(row["presenter_instruction_id"])
    instruction = get_instruction(instruction_id, DB_PATH) or {}
    existing_status = str(instruction.get("status") or "")
    if status == "EXECUTED" and existing_status == "VALIDATED":
        transition_instruction(instruction_id, "EXECUTING", reason="MT5 terminal reported lifecycle action complete.", db_path=DB_PATH, expected_statuses=("VALIDATED",))
        existing_status = "EXECUTING"
    if status == "EXECUTED" and existing_status == "EXECUTING":
        transition_instruction(instruction_id, "EXECUTED", reason="MT5 terminal confirmed the lifecycle change.",
            execution_receipt={"ticket": str(row["ticket"]), "mode": str(row["mode"]), "action_id": action_id},
            db_path=DB_PATH, expected_statuses=("EXECUTING",))
    elif status in {"FAILED", "SKIPPED"} and existing_status in {"VALIDATED", "EXECUTING"}:
        transition_instruction(instruction_id, "WAITING", reason=str(body.get("message") or status)[:500],
            db_path=DB_PATH, expected_statuses=(existing_status,))
    return {"ok": True, "action_id": action_id, "status": status}
