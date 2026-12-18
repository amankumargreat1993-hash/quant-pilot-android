"""Atomic, Demo-only NSE presenter lifecycle actions.

This module mutates only the local paper-trading SQLite ledger. It does not
call brokers, place exchange orders, or authorize real-money execution.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from execution_alerts import record_execution_alert, channel_from_reason


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _finite_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _append_instruction_event(con: sqlite3.Connection, instruction_id: str,
                              old_status: str, new_status: str, event_type: str,
                              details: dict[str, Any], now: str) -> None:
    con.execute(
        """INSERT INTO presenter_instruction_events
           (instruction_id,old_status,new_status,event_type,details_json,created_at)
           VALUES(?,?,?,?,?,?)""",
        (instruction_id, old_status, new_status, event_type, _json(details), now),
    )


def _finish_instruction(con: sqlite3.Connection, instruction: sqlite3.Row,
                        receipt: dict[str, Any], reason: str, now: str) -> None:
    instruction_id = str(instruction["id"])
    old = str(instruction["status"])
    if old != "EXECUTING":
        raise RuntimeError("Presenter instruction is not claimed for execution.")
    con.execute(
        """UPDATE presenter_instructions SET status='EXECUTED',reason=?,
           execution_receipt_json=?,updated_at=? WHERE id=? AND status='EXECUTING'""",
        (reason[:500], _json(receipt), now, instruction_id),
    )
    if con.execute("SELECT changes() AS n").fetchone()["n"] != 1:
        raise RuntimeError("Concurrent presenter instruction completion detected.")
    _append_instruction_event(con, instruction_id, old, "EXECUTED", "STATUS_TRANSITION",
                              {"reason": reason, "execution_receipt": receipt}, now)


def apply_nse_lifecycle_action(
    db_path: str | Path,
    instruction_id: str,
    *,
    current_price: float | None,
) -> dict[str, Any]:
    """Apply a claimed, validated lifecycle action exactly once.

    `current_price` must be supplied by the caller from a fresh broker REST
    quote. This function rejects missing, non-finite or non-positive prices.
    The trade mutation, audit event and instruction completion share one
    `BEGIN IMMEDIATE` transaction.
    """
    price = _finite_positive(current_price)

    path = Path(db_path)
    con = sqlite3.connect(path, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=20000")
    try:
        con.execute("BEGIN IMMEDIATE")
        instruction = con.execute(
            "SELECT * FROM presenter_instructions WHERE id=?", (instruction_id,)
        ).fetchone()
        if not instruction:
            raise KeyError("Presenter instruction not found.")
        if instruction["market_type"] != "NSE_OPTIONS":
            raise ValueError("Only NSE_OPTIONS presenter lifecycle actions are supported here.")
        if instruction["status"] != "EXECUTING":
            raise RuntimeError("Presenter instruction must be atomically claimed before lifecycle execution.")

        try:
            command = json.loads(instruction["payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            raise ValueError("Stored validated presenter command is unreadable.")
        if command.get("valid") is not True or command.get("status") != "VALIDATED":
            raise ValueError("Stored presenter command is not a validated instruction.")
        command_type = str(instruction["command_type"] or "UNKNOWN").upper()
        if command.get("command_type") != command_type:
            raise ValueError("Stored command type does not match its instruction ledger row.")

        # A deterministic primary key and the write lock protect retries even
        # after a process restart or a response loss.
        event_id = hashlib.sha256(("presenter-lifecycle:" + instruction_id).encode()).hexdigest()[:32]
        prior_event = con.execute(
            "SELECT new_values_json FROM trade_lifecycle_events WHERE id=?", (event_id,)
        ).fetchone()
        if prior_event:
            prior = json.loads(prior_event["new_values_json"] or "{}")
            receipt = prior.get("receipt") or {}
            _finish_instruction(con, instruction, receipt, "Recovered previously committed lifecycle action.", _now())
            con.commit()
            return {"executed": True, "duplicate": True, **(prior.get("result") or {}), "receipt": receipt}

        now = _now()
        if command_type == "CANCEL":
            pending_id = str(command.get("pending_instruction_id") or "").strip()
            if not pending_id or pending_id == instruction_id:
                raise ValueError("CANCEL requires a different, exact pending instruction ID.")
            pending = con.execute(
                "SELECT * FROM presenter_instructions WHERE id=? AND session_id=?",
                (pending_id, instruction["session_id"]),
            ).fetchone()
            if not pending or pending["status"] not in {"RECEIVED", "VALIDATED", "WAITING"}:
                raise ValueError("The exact target instruction is not pending or is not in this stream session.")
            old_pending = str(pending["status"])
            con.execute(
                "UPDATE presenter_instructions SET status='CANCELLED',reason=?,updated_at=? WHERE id=? AND status=?",
                (f"Cancelled by presenter instruction {instruction_id}.", now, pending_id, old_pending),
            )
            _append_instruction_event(con, pending_id, old_pending, "CANCELLED", "CANCELLED_BY_PRESENTER",
                                      {"cancelling_instruction_id": instruction_id}, now)
            receipt = {"pending_instruction_id": pending_id, "action": "CANCEL"}
            result = {"action": "CANCEL", "cancelled_instruction_id": pending_id}
            con.execute(
                "INSERT INTO trade_lifecycle_events(id,trade_id,instruction_id,event_type,old_values_json,new_values_json,created_at) VALUES(?,?,?,?,?,?,?)",
                (event_id, pending_id, instruction_id, "CANCEL", _json({"status": old_pending}),
                 _json({"status": "CANCELLED", "receipt": receipt, "result": result}), now),
            )
            _finish_instruction(con, instruction, receipt, "Exact pending instruction cancelled.", now)
            con.commit()
            return {"executed": True, **result, "receipt": receipt}

        if price is None:
            raise ValueError("A fresh, positive broker quote is required for presenter lifecycle actions.")

        trade_id = str(command.get("target_trade_id") or "").strip()
        if not trade_id:
            raise ValueError(f"{command_type} requires an exact target trade ID.")
        trade = con.execute(
            "SELECT * FROM trades WHERE id=? AND status='OPEN'", (trade_id,)
        ).fetchone()
        if not trade:
            raise ValueError("The exact target paper position is not open.")
        underlying = str(command.get("underlying") or "").upper()
        if trade["underlying"] != underlying or trade["underlying"] != instruction["source_asset"]:
            raise ValueError("Target trade underlying does not match the presenter's selected source asset.")
        old_values = {key: trade[key] for key in (
            "status", "quantity", "stop_loss", "target", "current_ltp", "costs", "realised_pnl"
        )}
        result: dict[str, Any]
        receipt: dict[str, Any]
        event_type = command_type

        if command_type == "MODIFY_SL":
            new_sl = _finite_positive(command.get("stop_loss"))
            old_sl = float(trade["stop_loss"])
            old_target = float(trade["target"])
            if new_sl is None or not old_sl < new_sl < min(price, old_target):
                raise ValueError("New stop-loss must tighten the existing stop and remain below both fresh LTP and target.")
            con.execute("UPDATE trades SET stop_loss=?,current_ltp=? WHERE id=? AND status='OPEN'",
                        (new_sl, price, trade_id))
            result = {"action": command_type, "trade_id": trade_id, "old_stop_loss": old_sl, "new_stop_loss": new_sl}

        elif command_type == "MODIFY_TARGET":
            new_target = _finite_positive(command.get("target"))
            old_target = float(trade["target"])
            if new_target is None or new_target <= price or math.isclose(new_target, old_target, rel_tol=0, abs_tol=1e-9):
                raise ValueError("New target must be different from the existing target and above fresh LTP.")
            con.execute("UPDATE trades SET target=?,current_ltp=? WHERE id=? AND status='OPEN'",
                        (new_target, price, trade_id))
            result = {"action": command_type, "trade_id": trade_id, "old_target": old_target, "new_target": new_target}

        elif command_type == "PARTIAL_EXIT":
            quantity = command.get("quantity")
            try:
                quantity = int(quantity)
            except (TypeError, ValueError):
                quantity = 0
            current_qty = int(trade["quantity"])
            lot_size = trade["lot_size"]
            if not lot_size or int(lot_size) <= 0:
                raise ValueError("Legacy trade has no verified lot-size metadata; partial exit is blocked.")
            if quantity <= 0 or quantity >= current_qty or quantity % int(lot_size) != 0:
                raise ValueError("Partial exit quantity must be a positive whole-lot amount smaller than the open quantity.")
            prior_costs = float(trade["costs"] or 0)
            allocated_costs = prior_costs * quantity / current_qty
            remaining_costs = prior_costs - allocated_costs
            gross = (price - float(trade["entry"])) * quantity
            net = gross - allocated_costs
            prior_realised = float(trade["realised_pnl"] or 0)
            remaining_qty = current_qty - quantity
            con.execute(
                "UPDATE trades SET quantity=?,costs=?,current_ltp=?,realised_pnl=? WHERE id=? AND status='OPEN'",
                (remaining_qty, remaining_costs, price, prior_realised + net, trade_id),
            )
            fill_id = hashlib.sha256(("presenter-exit:" + instruction_id).encode()).hexdigest()[:32]
            con.execute(
                "INSERT INTO trade_exit_fills(id,trade_id,instruction_id,quantity,exit_price,costs_allocated,realised_pnl,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (fill_id, trade_id, instruction_id, quantity, price, allocated_costs, net, now),
            )
            result = {"action": command_type, "trade_id": trade_id, "exited_quantity": quantity,
                      "remaining_quantity": remaining_qty, "exit_price": price, "realised_pnl": net}

        elif command_type == "FULL_EXIT":
            quantity = int(trade["quantity"])
            costs = float(trade["costs"] or 0)
            gross = (price - float(trade["entry"])) * quantity
            net = gross - costs
            total_realised = float(trade["realised_pnl"] or 0) + net
            con.execute(
                "UPDATE trades SET status='CLOSED',current_ltp=?,exit=?,pnl=?,realised_pnl=?,exit_reason='PRESENTER_FULL_EXIT',closed_at=? WHERE id=? AND status='OPEN'",
                (price, price, total_realised, total_realised, now, trade_id),
            )
            fill_id = hashlib.sha256(("presenter-exit:" + instruction_id).encode()).hexdigest()[:32]
            con.execute(
                "INSERT INTO trade_exit_fills(id,trade_id,instruction_id,quantity,exit_price,costs_allocated,realised_pnl,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (fill_id, trade_id, instruction_id, quantity, price, costs, net, now),
            )
            result = {"action": command_type, "trade_id": trade_id, "exited_quantity": quantity,
                      "remaining_quantity": 0, "exit_price": price, "realised_pnl": total_realised}

        else:
            raise ValueError(f"Unsupported presenter lifecycle action: {command_type}.")

        receipt = {"trade_id": trade_id, "action": command_type, "instruction_id": instruction_id}
        new_values = {"result": result, "receipt": receipt,
                      "trade": {key: (result.get(key) if key in result else None) for key in (
                          "quantity", "remaining_quantity", "new_stop_loss", "new_target", "realised_pnl")}}
        con.execute(
            "INSERT INTO trade_lifecycle_events(id,trade_id,instruction_id,event_type,old_values_json,new_values_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (event_id, trade_id, instruction_id, event_type, _json(old_values), _json(new_values), now),
        )
        if command_type in {"PARTIAL_EXIT", "FULL_EXIT"}:
            record_execution_alert(
                con, event_key=f"paper:{trade_id}:presenter-exit:{instruction_id}", mode="DEMO",
                broker=str(trade["broker"] or "PAPER"),
                event_type="PARTIAL_EXIT_FILL" if command_type == "PARTIAL_EXIT" else "FULL_EXIT_FILL",
                channel_name=channel_from_reason(trade["reason"]), symbol=str(trade["symbol"]),
                quantity=result.get("exited_quantity"), fill_price=price,
                order_id=f"PAPER-{event_id}", position_ref=trade_id, source="PRESENTER_PAPER_LIFECYCLE",
            )
        _finish_instruction(con, instruction, receipt, f"{command_type} applied to Demo paper trade {trade_id}.", now)
        con.commit()
        return {"executed": True, **result, "receipt": receipt}
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
