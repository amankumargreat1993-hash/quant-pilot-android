"""Automatic broker order lifecycle for Zerodha Kite and Angel One SmartAPI.

This module separates broker-confirmed order/position state from the local paper
ledger. It never treats a successful place_order response as a fill. Entry fills
are reconciled before protective stops are sent; partial and full exits cancel
and reconcile protection before reducing the broker position.
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from execution_alerts import ensure_execution_alerts, record_execution_alert


TERMINAL_ORDER_STATES = {"COMPLETE", "COMPLETED", "FILLED", "REJECTED", "CANCELLED", "CANCELED"}
ACTIVE_STOP_STATES = {"OPEN", "OPEN PENDING", "TRIGGER PENDING", "TRIGGER_PENDING", "PENDING", "NEW", "AMO REQ RECEIVED", "VALIDATION PENDING"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if math.isfinite(out) else default
    except (TypeError, ValueError):
        return default


class OrderAdapter(Protocol):
    broker: str
    def place_entry(self, *, symbol: str, token: int, quantity: int, tag: str) -> str: ...
    def place_stop(self, *, symbol: str, token: int, quantity: int, stop: float, tag: str, tick_size: float = 0.05) -> str: ...
    def place_exit(self, *, symbol: str, token: int, quantity: int, tag: str) -> str: ...
    def modify_stop(self, *, order_id: str, symbol: str, token: int, quantity: int, stop: float, tick_size: float = 0.05) -> str: ...
    def cancel_order(self, *, order_id: str, variety: str) -> str: ...
    def order_info(self, order_id: str) -> dict[str, Any]: ...
    def find_order_by_tag(self, tag: str) -> str: ...
    def ltp(self, *, symbol: str, token: int) -> float: ...


@dataclass
class EntryRequest:
    instruction_id: str
    session_id: str
    channel_name: str
    channel_url: str
    mode: str
    broker: str
    underlying: str
    symbol: str
    token: int
    expiry: str
    strike: float
    option_type: str
    lot_size: int
    quantity: int
    entry_reference: float
    stop_loss: float
    target: float
    max_risk: float
    estimated_costs: float = 0.0
    tick_size: float = 0.05


class _ClosingConnection(sqlite3.Connection):
    """SQLite connection whose context manager always closes the handle."""
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.commit()
            else:
                self.rollback()
        finally:
            self.close()
        return False


class BrokerAutoExecution:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=20, isolation_level=None, factory=_ClosingConnection)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=20000")
        return con

    def init_db(self) -> None:
        with self._connect() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS qp_auto_positions (
                id TEXT PRIMARY KEY, presenter_instruction_id TEXT NOT NULL UNIQUE,
                session_id TEXT NOT NULL, channel_name TEXT NOT NULL, channel_url TEXT,
                mode TEXT NOT NULL, broker TEXT NOT NULL, underlying TEXT NOT NULL,
                symbol TEXT NOT NULL, token INTEGER NOT NULL, expiry TEXT NOT NULL,
                strike REAL NOT NULL, option_type TEXT NOT NULL, side TEXT NOT NULL DEFAULT 'BUY',
                quantity INTEGER NOT NULL DEFAULT 0, original_quantity INTEGER NOT NULL,
                entry_order_id TEXT, stop_order_id TEXT, entry_price REAL NOT NULL,
                stop_loss REAL NOT NULL, target REAL NOT NULL, current_ltp REAL,
                realised_pnl REAL NOT NULL DEFAULT 0, status TEXT NOT NULL,
                opened_at TEXT, updated_at TEXT NOT NULL, closed_at TEXT,
                exit_reason TEXT, error TEXT, initial_risk REAL NOT NULL DEFAULT 0,
                partial_exit_done INTEGER NOT NULL DEFAULT 0, meta_json TEXT NOT NULL DEFAULT '{}'
            )""")
            con.execute("""CREATE TABLE IF NOT EXISTS qp_auto_orders (
                id TEXT PRIMARY KEY, position_id TEXT NOT NULL, broker TEXT NOT NULL,
                broker_order_id TEXT NOT NULL, purpose TEXT NOT NULL, side TEXT NOT NULL,
                quantity INTEGER NOT NULL, status TEXT NOT NULL, filled_quantity INTEGER NOT NULL DEFAULT 0,
                average_price REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, raw_json TEXT NOT NULL DEFAULT '{}',
                UNIQUE(broker, broker_order_id)
            )""")
            con.execute("""CREATE TABLE IF NOT EXISTS qp_auto_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, position_id TEXT NOT NULL,
                event_type TEXT NOT NULL, details_json TEXT NOT NULL, created_at TEXT NOT NULL
            )""")
            columns = {row[1] for row in con.execute("PRAGMA table_info(qp_auto_positions)").fetchall()}
            for name, declaration in (("initial_risk", "REAL NOT NULL DEFAULT 0"),
                                      ("partial_exit_done", "INTEGER NOT NULL DEFAULT 0")):
                if name not in columns:
                    con.execute(f"ALTER TABLE qp_auto_positions ADD COLUMN {name} {declaration}")
            con.execute("UPDATE qp_auto_positions SET initial_risk=MAX(0.01,entry_price-stop_loss) WHERE initial_risk<=0")
            con.execute("CREATE INDEX IF NOT EXISTS idx_qp_auto_positions_status ON qp_auto_positions(status, broker, mode)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_qp_auto_events_position ON qp_auto_events(position_id, id)")
            ensure_execution_alerts(con)

    def _event(self, con: sqlite3.Connection, position_id: str, event: str, details: dict[str, Any]) -> None:
        cursor = con.execute("INSERT INTO qp_auto_events(position_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                             (position_id, event, _json(details), now_iso()))
        # Only confirmed fills produce sounds. ENTRY_ORDER_SUBMITTED and other
        # acknowledgements are intentionally excluded until order_info confirms qty.
        fill_event_map = {
            "POSITION_PROTECTED": "ENTRY_FILL",
            "PARTIAL_EXIT": "PARTIAL_EXIT_FILL",
            "FULL_EXIT": "FULL_EXIT_FILL",
            "BROKER_STOP_FILLED": "PROTECTIVE_STOP_FILL",
            "EMERGENCY_FLATTENED": "EMERGENCY_EXIT_FILL",
        }
        alert_type = fill_event_map.get(str(event).upper())
        if not alert_type:
            return
        position = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
        if not position:
            return
        if event == "POSITION_PROTECTED":
            order_id = str(position["entry_order_id"] or "")
        elif event == "BROKER_STOP_FILLED":
            order_id = str(details.get("stop_order_id") or position["stop_order_id"] or "")
        else:
            order_id = str(details.get("exit_order_id") or details.get("order_id") or "")
        quantity = details.get("filled_quantity", details.get("quantity", details.get("closed_quantity")))
        fill_price = details.get("average_price", details.get("fill_price"))
        if order_id:
            stable_fill = str(quantity if quantity is not None else cursor.lastrowid)
            event_key = f"broker:{position['mode']}:{position['broker']}:{order_id}:{stable_fill}"
        else:
            event_key = f"broker-event:{cursor.lastrowid}"
        record_execution_alert(
            con, event_key=event_key, mode=str(position["mode"]), broker=str(position["broker"]),
            event_type=alert_type, channel_name=str(position["channel_name"] or ""),
            symbol=str(position["symbol"] or ""), quantity=quantity, fill_price=fill_price,
            order_id=order_id, position_ref=str(position_id), source="NSE_BROKER_AUTO_EXECUTION",
        )

    @staticmethod
    def _normalise_order(raw: dict[str, Any]) -> dict[str, Any]:
        status = str(raw.get("status") or raw.get("orderstatus") or "UNKNOWN").strip().upper().replace("_", " ")
        filled = int(_num(raw.get("filled_quantity", raw.get("filledshares", raw.get("filled_qty", 0)))))
        average = _num(raw.get("average_price", raw.get("averageprice", raw.get("avg_price", 0))))
        return {"status": status, "filled_quantity": max(0, filled), "average_price": max(0.0, average), "raw": raw}

    def _save_order(self, con: sqlite3.Connection, position: sqlite3.Row | dict[str, Any],
                    order_id: str, purpose: str, side: str, quantity: int,
                    info: dict[str, Any] | None = None) -> None:
        info = info or {"status": "SUBMITTED", "filled_quantity": 0, "average_price": 0, "raw": {}}
        con.execute("""INSERT INTO qp_auto_orders
            (id,position_id,broker,broker_order_id,purpose,side,quantity,status,filled_quantity,average_price,created_at,updated_at,raw_json)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(broker,broker_order_id) DO UPDATE SET status=excluded.status,
              filled_quantity=excluded.filled_quantity,average_price=excluded.average_price,
              updated_at=excluded.updated_at,raw_json=excluded.raw_json""",
            (uuid.uuid4().hex, position["id"], position["broker"], str(order_id), purpose, side,
             int(quantity), info["status"], int(info["filled_quantity"]), float(info["average_price"]),
             now_iso(), now_iso(), _json(info.get("raw") or {})))

    def open_position(self, request: EntryRequest, adapter: OrderAdapter) -> dict[str, Any]:
        mode = request.mode.upper()
        if mode not in {"DEMO", "LIVE"}:
            raise ValueError("Execution mode must be DEMO or LIVE.")
        if adapter.broker != request.broker.upper():
            raise ValueError("Broker adapter does not match the requested broker.")
        if request.quantity <= 0 or request.lot_size <= 0 or request.quantity % request.lot_size:
            raise ValueError("Quantity must be a positive whole number of lots.")
        if not math.isfinite(request.tick_size) or request.tick_size <= 0:
            raise ValueError("Instrument tick size must be a positive finite value.")
        if not (0 < request.stop_loss < request.entry_reference < request.target):
            raise ValueError("Long option entry requires SL < entry < target.")
        if not all(math.isfinite(x) and x > 0 for x in (request.entry_reference, request.stop_loss, request.target)):
            raise ValueError("Entry/SL/target values must be finite and positive.")
        estimated_risk = (request.entry_reference - request.stop_loss) * request.quantity + request.estimated_costs
        if estimated_risk > request.max_risk:
            raise ValueError(f"Estimated loss {estimated_risk:.2f} exceeds configured risk cap {request.max_risk:.2f}.")

        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            prior = con.execute("SELECT * FROM qp_auto_positions WHERE presenter_instruction_id=?",
                                (request.instruction_id,)).fetchone()
            if prior:
                con.commit()
                return {"position": dict(prior), "duplicate": True}
            pid = uuid.uuid4().hex
            now = now_iso()
            con.execute("""INSERT INTO qp_auto_positions
              (id,presenter_instruction_id,session_id,channel_name,channel_url,mode,broker,underlying,symbol,token,expiry,
               strike,option_type,quantity,original_quantity,entry_price,stop_loss,target,status,updated_at,initial_risk,meta_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'ENTRY_PENDING',?,?,?)""",
              (pid, request.instruction_id, request.session_id, request.channel_name, request.channel_url,
               mode, request.broker.upper(), request.underlying.upper(), request.symbol, request.token,
               request.expiry, request.strike, request.option_type.upper(), 0, request.quantity,
               request.entry_reference, request.stop_loss, request.target, now,
               request.entry_reference - request.stop_loss,
               _json({"requested_quantity": request.quantity, "estimated_risk": estimated_risk})))
            row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (pid,)).fetchone()
            self._event(con, pid, "ENTRY_REQUESTED", {"mode": mode, "broker": request.broker,
                        "symbol": request.symbol, "requested_quantity": request.quantity,
                        "reference_price": request.entry_reference, "stop_loss": request.stop_loss,
                        "target": request.target, "channel_name": request.channel_name})
            con.execute("UPDATE qp_auto_positions SET meta_json=? WHERE id=?",
                        (_json({"requested_quantity": request.quantity, "estimated_risk": estimated_risk,
                                "lot_size": request.lot_size, "tick_size": request.tick_size,
                                "entry_tag": "QP" + request.instruction_id[:10]}), pid))
            con.commit()
        except Exception:
            con.rollback(); raise
        finally:
            con.close()

        # Stable short tag permits reconciliation after an HTTP timeout/response loss.
        tag = "QP" + request.instruction_id[:10]
        try:
            order_id = adapter.place_entry(symbol=request.symbol, token=request.token,
                                           quantity=request.quantity, tag=tag)
            if not order_id:
                raise RuntimeError("Broker accepted no identifiable order ID.")
            info = self._normalise_order(adapter.order_info(order_id))
            with self._connect() as con:
                con.execute("BEGIN IMMEDIATE")
                row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (pid,)).fetchone()
                self._save_order(con, row, order_id, "ENTRY", "BUY", request.quantity, info)
                con.execute("UPDATE qp_auto_positions SET entry_order_id=?,updated_at=? WHERE id=?",
                            (order_id, now_iso(), pid))
                self._event(con, pid, "ENTRY_ORDER_SUBMITTED", {"order_id": order_id, **{k: info[k] for k in ("status", "filled_quantity", "average_price")}})
                con.commit()
            return self.reconcile_position(pid, adapter)
        except Exception as exc:
            # A transport timeout can occur after the broker has accepted an order.
            # Reconcile the unique tag before declaring an unknown outcome.
            try:
                recovered_id = adapter.find_order_by_tag(tag)
                if recovered_id:
                    with self._connect() as con:
                        con.execute("UPDATE qp_auto_positions SET entry_order_id=?,status='ENTRY_PENDING',updated_at=? WHERE id=?",
                                    (recovered_id, now_iso(), pid))
                    return self.reconcile_position(pid, adapter)
            except Exception:
                pass
            # Never submit a second entry on ambiguous transport errors. The durable
            # ENTRY_UNKNOWN record remains visible and is not retried.
            with self._connect() as con:
                con.execute("UPDATE qp_auto_positions SET status='ENTRY_UNKNOWN',error=?,updated_at=? WHERE id=? AND status='ENTRY_PENDING'",
                            (f"{type(exc).__name__}: {str(exc)[:400]}", now_iso(), pid))
                self._event(con, pid, "ENTRY_UNKNOWN", {"error": f"{type(exc).__name__}: {str(exc)[:400]}"})
            raise

    def get_position(self, position_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
            return dict(row) if row else None

    def find_for_instruction(self, instruction_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM qp_auto_positions WHERE presenter_instruction_id=?", (instruction_id,)).fetchone()
            return dict(row) if row else None

    def _protect_entry_fill(self, position_id: str, pos: dict[str, Any], adapter: OrderAdapter,
                            entry_info: dict[str, Any]) -> tuple[int, str, dict[str, Any] | None]:
        """Keep every confirmed entry fill protected while a partial entry is cancelled/reconciled."""
        meta = json.loads(pos.get("meta_json") or "{}")
        entry_filled = max(0, int(entry_info.get("filled_quantity") or 0))
        if entry_filled <= 0:
            return 0, "", None
        stop_id = str(pos.get("stop_order_id") or "")
        if not stop_id:
            stop_id = adapter.find_order_by_tag("QPSL" + position_id[:10]) or ""
        stop_info = self._normalise_order(adapter.order_info(stop_id)) if stop_id else None
        stop_filled = min(entry_filled, int(stop_info["filled_quantity"])) if stop_info else 0
        net_quantity = max(0, entry_filled - stop_filled)
        tick_size = float(meta.get("tick_size") or 0.05)
        if net_quantity <= 0:
            return 0, "", stop_info

        if stop_info and stop_info["status"] in ACTIVE_STOP_STATES and stop_filled == 0:
            raw = stop_info.get("raw") or {}
            raw_qty = raw.get("quantity", raw.get("qty", raw.get("orderqty")))
            if raw_qty is None or int(_num(raw_qty)) != net_quantity:
                adapter.modify_stop(order_id=stop_id, symbol=pos["symbol"], token=int(pos["token"]),
                                    quantity=net_quantity, stop=float(pos["stop_loss"]), tick_size=tick_size)
                stop_info = self._normalise_order(adapter.order_info(stop_id))
                if stop_info["status"] not in ACTIVE_STOP_STATES:
                    raise RuntimeError(f"Modified protective stop is not active ({stop_info['status']}).")
                raw = stop_info.get("raw") or {}
                verified_qty = raw.get("quantity", raw.get("qty", raw.get("orderqty")))
                if verified_qty is not None and int(_num(verified_qty)) != net_quantity:
                    raise RuntimeError(f"Protective stop quantity {verified_qty} does not match confirmed open quantity {net_quantity}.")
            return net_quantity, stop_id, stop_info

        # A partially filled or terminal stop must be terminal before a replacement
        # is placed; this prevents two active SELL orders from over-closing the trade.
        if stop_info and stop_info["status"] in ACTIVE_STOP_STATES:
            adapter.cancel_order(order_id=stop_id, variety="STOPLOSS")
            stop_info = self._normalise_order(adapter.order_info(stop_id))
            if stop_info["status"] not in {"CANCELLED", "CANCELED", "REJECTED", "COMPLETE", "COMPLETED", "FILLED"}:
                raise RuntimeError(f"Old protective stop is still active ({stop_info['status']}).")
            stop_filled = min(entry_filled, int(stop_info["filled_quantity"]))
            net_quantity = max(0, entry_filled - stop_filled)
            if net_quantity <= 0:
                return 0, "", stop_info

        replacement_tag = "QPSR" + position_id[:6] + str(entry_filled)[-3:] + str(stop_filled)[-3:]
        replacement_id = adapter.find_order_by_tag(replacement_tag) or adapter.place_stop(
            symbol=pos["symbol"], token=int(pos["token"]), quantity=net_quantity,
            stop=float(pos["stop_loss"]), tag=replacement_tag, tick_size=tick_size)
        replacement_info = self._normalise_order(adapter.order_info(replacement_id))
        if replacement_info["status"] not in ACTIVE_STOP_STATES:
            raise RuntimeError(f"Replacement protective stop is not active ({replacement_info['status']}).")
        raw = replacement_info.get("raw") or {}
        raw_qty = raw.get("quantity", raw.get("qty", raw.get("orderqty")))
        if raw_qty is not None and int(_num(raw_qty)) != net_quantity:
            raise RuntimeError(f"Replacement stop quantity {raw_qty} does not match open quantity {net_quantity}.")
        return net_quantity, replacement_id, replacement_info

    def _recover_partial_entry(self, position_id: str, pos: dict[str, Any],
                               adapter: OrderAdapter) -> dict[str, Any]:
        """Retry cancellation after a partial fill; keep the known filled quantity protected."""
        entry_order_id = str(pos.get("entry_order_id") or "")
        if not entry_order_id:
            meta = json.loads(pos.get("meta_json") or "{}")
            entry_order_id = adapter.find_order_by_tag(str(meta.get("entry_tag") or ""))
        if not entry_order_id:
            self._set_state(position_id, "CRITICAL_RECOVERY", error="Partial entry cancellation is pending but the broker order cannot be found.",
                            event="ENTRY_CANCEL_ORDER_NOT_FOUND", details={})
            return {"position": self.get_position(position_id), "pending": True}
        entry_info = self._normalise_order(adapter.order_info(entry_order_id))
        if entry_info["status"] not in TERMINAL_ORDER_STATES:
            try:
                adapter.cancel_order(order_id=entry_order_id, variety="NORMAL")
            except Exception:
                # A cancel HTTP response can be lost after broker acceptance. Always
                # read the broker order book again before changing local state.
                pass
            entry_info = self._normalise_order(adapter.order_info(entry_order_id))

        try:
            net_qty, stop_id, stop_info = self._protect_entry_fill(position_id, pos, adapter, entry_info)
        except Exception as protection_error:
            self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Partial entry fill could not be fully protected: {protection_error}",
                            event="PARTIAL_ENTRY_PROTECTION_RECOVERY", details={"entry_order_id": entry_order_id, "entry": entry_info})
            return {"position": self.get_position(position_id), "pending": True, "error": str(protection_error)}

        fill_price = entry_info["average_price"] or float(pos["entry_price"])
        terminal = entry_info["status"] in TERMINAL_ORDER_STATES
        final_status = ("REJECTED" if terminal and int(entry_info["filled_quantity"]) <= 0
                        else "CLOSED" if net_qty <= 0 and terminal
                        else "OPEN" if terminal else "CRITICAL_RECOVERY")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
            meta = json.loads(row["meta_json"] or "{}")
            meta["entry_cancel_pending"] = not terminal
            meta["entry_cancel_last_status"] = entry_info["status"]
            if terminal:
                meta.pop("entry_cancel_pending", None)
            if stop_id and stop_info:
                self._save_order(con, row, stop_id, "PROTECTIVE_SL_ENTRY_RECOVERY", "SELL", net_qty, stop_info)
            pnl_from_stop = 0.0
            if net_qty <= 0 and entry_info["filled_quantity"] > 0 and stop_info:
                stop_px = stop_info["average_price"] or float(pos["stop_loss"])
                pnl_from_stop = (stop_px - fill_price) * int(entry_info["filled_quantity"])
            con.execute("""UPDATE qp_auto_positions SET quantity=?,entry_price=?,initial_risk=?,stop_order_id=?,status=?,
                realised_pnl=realised_pnl+?,meta_json=?,error=?,closed_at=?,updated_at=? WHERE id=?""",
                (net_qty, fill_price, max(0.01, fill_price - float(pos["stop_loss"])), stop_id or None,
                 final_status, pnl_from_stop, _json(meta), None if terminal else "Entry remainder cancellation is not yet confirmed; confirmed fills are protected.",
                 now_iso() if final_status == "CLOSED" else None, now_iso(), position_id))
            self._event(con, position_id, "PARTIAL_ENTRY_CANCEL_RECOVERED" if terminal else "PARTIAL_ENTRY_CANCEL_PENDING",
                        {"entry_order_id": entry_order_id, "entry_status": entry_info["status"],
                         "entry_filled_quantity": entry_info["filled_quantity"], "protected_open_quantity": net_qty,
                         "stop_order_id": stop_id, "stop_status": stop_info["status"] if stop_info else None})
            con.commit()
        return {"position": self.get_position(position_id), "entry": entry_info,
                "protective_stop": stop_info, "pending": not terminal}

    def reconcile_position(self, position_id: str, adapter: OrderAdapter) -> dict[str, Any]:
        pos = self.get_position(position_id)
        if not pos:
            raise KeyError("Automatic broker position not found.")
        if pos["status"] in {"CLOSED", "REJECTED"}:
            return {"position": pos, "terminal": True}
        meta_for_recovery = json.loads(pos.get("meta_json") or "{}")
        pending_exit = meta_for_recovery.get("pending_exit") if isinstance(meta_for_recovery, dict) else None
        if pos["status"] in {"EXIT_PENDING", "CRITICAL_RECOVERY"} and isinstance(pending_exit, dict):
            return self._market_exit(position_id, pos, adapter,
                                     int(pending_exit.get("quantity") or 0),
                                     str(pending_exit.get("reason") or "RECOVERED_EXIT"))
        if pos["status"] == "CRITICAL_RECOVERY":
            if meta_for_recovery.get("entry_cancel_pending"):
                return self._recover_partial_entry(position_id, pos, adapter)
            return {"position": pos, "terminal": True, "warning": "Broker reconciliation remains in CRITICAL_RECOVERY; no duplicate order was submitted."}
        if pos["status"] in {"ENTRY_PENDING", "ENTRY_UNKNOWN"}:
            entry_order_id = str(pos.get("entry_order_id") or "")
            if not entry_order_id:
                meta = json.loads(pos.get("meta_json") or "{}")
                entry_order_id = adapter.find_order_by_tag(str(meta.get("entry_tag") or ""))
                if not entry_order_id:
                    return {"position": pos, "pending": True, "warning": "Entry outcome remains unknown; no duplicate request was sent."}
                with self._connect() as con:
                    con.execute("UPDATE qp_auto_positions SET entry_order_id=?,status='ENTRY_PENDING',updated_at=? WHERE id=?",
                                (entry_order_id, now_iso(), position_id))
            info = self._normalise_order(adapter.order_info(entry_order_id))
            filled = info["filled_quantity"]
            if info["status"] in {"REJECTED", "CANCELLED", "CANCELED"} and filled <= 0:
                self._set_state(position_id, "REJECTED", error=info["status"], event="ENTRY_REJECTED", details=info)
                return {"position": self.get_position(position_id), "entry": info}
            if filled <= 0:
                return {"position": self.get_position(position_id), "entry": info, "pending": True}
            if info["status"] not in {"COMPLETE", "COMPLETED", "FILLED", "REJECTED", "CANCELLED", "CANCELED"}:
                # A partially filled entry must have its remaining quantity cancelled
                # before the exact final exposure can be opened for normal management.
                try:
                    adapter.cancel_order(order_id=entry_order_id, variety="NORMAL")
                    info = self._normalise_order(adapter.order_info(entry_order_id))
                except Exception:
                    info = self._normalise_order(adapter.order_info(entry_order_id))
                if info["status"] not in TERMINAL_ORDER_STATES:
                    meta = json.loads(pos.get("meta_json") or "{}")
                    meta["entry_cancel_pending"] = True
                    with self._connect() as con:
                        con.execute("UPDATE qp_auto_positions SET meta_json=?,status='CRITICAL_RECOVERY',updated_at=? WHERE id=?",
                                    (_json(meta), now_iso(), position_id))
                    return self._recover_partial_entry(position_id, self.get_position(position_id), adapter)
                filled = info["filled_quantity"]
            if filled <= 0:
                self._set_state(position_id, "REJECTED", error="Entry remainder was cancelled before any confirmed fill.",
                                event="ENTRY_CANCELLED_UNFILLED", details=info)
                return {"position": self.get_position(position_id), "entry": info}
            fill_price = info["average_price"] or float(pos["entry_price"])
            try:
                stop_tag = "QPSL" + position_id[:10]
                stop_id = adapter.find_order_by_tag(stop_tag) or adapter.place_stop(
                    symbol=pos["symbol"], token=int(pos["token"]), quantity=filled,
                    stop=float(pos["stop_loss"]), tag=stop_tag,
                    tick_size=float(json.loads(pos.get("meta_json") or "{}").get("tick_size") or 0.05))
                stop_info = self._normalise_order(adapter.order_info(stop_id))
                if stop_info["status"] not in ACTIVE_STOP_STATES:
                    raise RuntimeError(f"Protective stop was not accepted/active: {stop_info['status']}.")
            except Exception as protection_error:
                # If protection cannot be confirmed, attempt an immediate market
                # flatten. A rejection/unknown exit leaves a highly visible critical state.
                try:
                    emergency_id = adapter.place_exit(symbol=pos["symbol"], token=int(pos["token"]),
                                                      quantity=filled, tag="QPEM" + position_id[:9])
                    emergency = self._normalise_order(adapter.order_info(emergency_id))
                    if emergency["filled_quantity"] >= filled:
                        self._set_state(position_id, "CLOSED", error=None, event="EMERGENCY_FLATTENED",
                                        details={"reason": str(protection_error)[:300], "order_id": emergency_id,
                                                 "filled_quantity": emergency["filled_quantity"], "average_price": emergency["average_price"]})
                        return {"position": self.get_position(position_id), "emergency_exit": emergency}
                except Exception as flatten_error:
                    protection_error = RuntimeError(f"Stop placement failed ({protection_error}); emergency flatten failed ({flatten_error}).")
                self._set_state(position_id, "CRITICAL_RECOVERY", error=str(protection_error),
                                event="UNPROTECTED_POSITION_RECOVERY", details={"error": str(protection_error)[:500]})
                raise RuntimeError(f"Protective stop could not be verified; emergency recovery was attempted: {protection_error}")
            with self._connect() as con:
                con.execute("BEGIN IMMEDIATE")
                row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
                self._save_order(con, row, stop_id, "PROTECTIVE_SL", "SELL", filled, stop_info)
                con.execute("""UPDATE qp_auto_positions SET quantity=?,entry_price=?,initial_risk=?,stop_order_id=?,status='OPEN',
                    opened_at=COALESCE(opened_at,?),updated_at=?,error=NULL WHERE id=?""",
                    (filled, fill_price, max(0.01, fill_price - float(pos["stop_loss"])), stop_id, now_iso(), now_iso(), position_id))
                self._event(con, position_id, "POSITION_PROTECTED", {"filled_quantity": filled,
                            "average_price": fill_price, "stop_order_id": stop_id,
                            "stop_order_status": stop_info["status"]})
                con.commit()
            return {"position": self.get_position(position_id), "entry": info, "protective_stop": stop_info}
        if pos["status"] == "OPEN":
            # Reconcile a broker-triggered protective stop before checking the target.
            if pos.get("stop_order_id"):
                stop_info = self._normalise_order(adapter.order_info(str(pos["stop_order_id"])))
                stop_filled = min(int(pos["quantity"]), int(stop_info["filled_quantity"]))
                if stop_filled > 0:
                    fill_price = stop_info["average_price"] or float(pos["stop_loss"])
                    pnl = (fill_price - float(pos["entry_price"])) * stop_filled
                    remaining = int(pos["quantity"]) - stop_filled
                    if remaining and stop_info["status"] not in {"COMPLETE", "COMPLETED", "FILLED"}:
                        try:
                            adapter.cancel_order(order_id=str(pos["stop_order_id"]), variety="STOPLOSS")
                            stop_info = self._normalise_order(adapter.order_info(str(pos["stop_order_id"])))
                            if stop_info["status"] not in {"CANCELLED", "CANCELED", "REJECTED"}:
                                raise RuntimeError(f"Partial protective stop remains active after cancel ({stop_info['status']}).")
                            # Include any additional fill that occurred while the
                            # broker cancellation was in flight.
                            stop_filled = min(int(pos["quantity"]), int(stop_info["filled_quantity"]))
                            fill_price = stop_info["average_price"] or fill_price
                            pnl = (fill_price - float(pos["entry_price"])) * stop_filled
                            remaining = int(pos["quantity"]) - stop_filled
                        except Exception as cancel_error:
                            with self._connect() as con:
                                con.execute("BEGIN IMMEDIATE")
                                con.execute("UPDATE qp_auto_positions SET quantity=?,realised_pnl=realised_pnl+?,status='CRITICAL_RECOVERY',error=?,updated_at=? WHERE id=?",
                                    (remaining, pnl, f"Protective-stop partial-fill cancellation is unconfirmed: {cancel_error}"[:500], now_iso(), position_id))
                                self._event(con, position_id, "PARTIAL_STOP_CANCEL_UNCONFIRMED", {
                                    "stop_order_id": pos.get("stop_order_id"), "filled_quantity": stop_filled,
                                    "remaining_quantity": remaining, "error": str(cancel_error)[:300]})
                                con.commit()
                            return {"position": self.get_position(position_id), "stop": stop_info, "critical_recovery": True}
                    replacement_id = ""
                    replacement_info = None
                    if remaining:
                        try:
                            recovery_tag = "QPRP" + position_id[:9]
                            replacement_id = adapter.find_order_by_tag(recovery_tag) or adapter.place_stop(
                                symbol=pos["symbol"], token=int(pos["token"]), quantity=remaining,
                                stop=float(pos["stop_loss"]), tag=recovery_tag,
                                tick_size=float(json.loads(pos.get("meta_json") or "{}").get("tick_size") or 0.05))
                            replacement_info = self._normalise_order(adapter.order_info(replacement_id))
                            if replacement_info["status"] not in ACTIVE_STOP_STATES:
                                raise RuntimeError("Replacement stop is not active after partial stop fill.")
                        except Exception as recovery_error:
                            with self._connect() as con:
                                con.execute("UPDATE qp_auto_positions SET quantity=?,realised_pnl=realised_pnl+?,stop_order_id=NULL,status='CRITICAL_RECOVERY',error=?,updated_at=? WHERE id=?",
                                    (remaining, pnl, str(recovery_error)[:500], now_iso(), position_id))
                                self._event(con, position_id, "PARTIAL_STOP_RECOVERY_FAILED", {"filled": stop_filled, "remaining": remaining, "error": str(recovery_error)[:300]})
                            return {"position": self.get_position(position_id), "stop": stop_info, "critical_recovery": True}
                    with self._connect() as con:
                        con.execute("BEGIN IMMEDIATE")
                        current = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
                        if replacement_id:
                            self._save_order(con, current, replacement_id, "PROTECTIVE_SL_RECOVERY", "SELL", remaining, replacement_info)
                        con.execute("UPDATE qp_auto_positions SET quantity=?,realised_pnl=realised_pnl+?,status=?,stop_order_id=?,exit_reason='STOP_LOSS',closed_at=?,updated_at=?,error=NULL WHERE id=?",
                                    (remaining, pnl, "OPEN" if remaining else "CLOSED", replacement_id or None, now_iso() if not remaining else None, now_iso(), position_id))
                        self._event(con, position_id, "BROKER_STOP_FILLED", {"stop_order_id": pos.get("stop_order_id"), "filled_quantity": stop_filled, "fill_price": fill_price, "remaining_quantity": remaining, "replacement_stop": replacement_id})
                    return {"position": self.get_position(position_id), "stop": stop_info}
                elif stop_info["status"] not in ACTIVE_STOP_STATES:
                    # A cancelled/rejected stop with no reported fill is not safe to
                    # ignore. Recreate protection by stable tag; contradictory FILLED
                    # with zero quantity is ambiguous and must stop automation.
                    if stop_info["status"] in {"COMPLETE", "COMPLETED", "FILLED"}:
                        self._set_state(position_id, "CRITICAL_RECOVERY",
                            error="Broker reports protective stop filled but reports zero filled quantity.",
                            event="STOP_FILL_STATUS_CONTRADICTION", details=stop_info)
                        return {"position": self.get_position(position_id), "stop": stop_info, "critical_recovery": True}
                    try:
                        recovery_meta = json.loads(pos.get("meta_json") or "{}")
                        recovery_tag = "QPRX" + position_id[:9]
                        recovered_stop = adapter.find_order_by_tag(recovery_tag) or adapter.place_stop(
                            symbol=pos["symbol"], token=int(pos["token"]), quantity=int(pos["quantity"]),
                            stop=float(pos["stop_loss"]), tag=recovery_tag,
                            tick_size=float(recovery_meta.get("tick_size") or 0.05))
                        recovered_info = self._normalise_order(adapter.order_info(recovered_stop))
                        if recovered_info["status"] not in ACTIVE_STOP_STATES:
                            raise RuntimeError(f"Replacement stop not active ({recovered_info['status']}).")
                        with self._connect() as con:
                            con.execute("BEGIN IMMEDIATE")
                            current = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
                            self._save_order(con, current, recovered_stop, "PROTECTIVE_SL_RECOVERY", "SELL", int(pos["quantity"]), recovered_info)
                            con.execute("UPDATE qp_auto_positions SET stop_order_id=?,updated_at=?,error=NULL WHERE id=?",
                                        (recovered_stop, now_iso(), position_id))
                            self._event(con, position_id, "PROTECTIVE_STOP_RECREATED", {
                                "previous_stop_order_id": pos.get("stop_order_id"),
                                "previous_stop_status": stop_info["status"],
                                "replacement_stop_order_id": recovered_stop,
                            })
                            con.commit()
                        pos = self.get_position(position_id) or pos
                    except Exception as recovery_error:
                        self._set_state(position_id, "CRITICAL_RECOVERY",
                            error=f"Protective stop became inactive and recreation failed: {recovery_error}",
                            event="PROTECTIVE_STOP_RECREATION_FAILED", details={"previous_stop": stop_info, "error": str(recovery_error)[:300]})
                        return {"position": self.get_position(position_id), "critical_recovery": True, "error": str(recovery_error)[:300]}
            ltp = adapter.ltp(symbol=pos["symbol"], token=int(pos["token"]))
            if not math.isfinite(ltp) or ltp <= 0:
                return {"position": pos, "warning": "Fresh broker quote unavailable; no management order sent."}
            with self._connect() as con:
                con.execute("UPDATE qp_auto_positions SET current_ltp=?,updated_at=? WHERE id=? AND status='OPEN'",
                            (ltp, now_iso(), position_id))
            # Broker-side SL remains active while the manager manages targets and R-based trailing.
            if pos["side"] == "BUY":
                if ltp >= float(pos["target"]):
                    return self.full_exit(position_id, adapter, reason="TARGET")
                entry = float(pos["entry_price"])
                initial_risk = max(0.01, float(pos.get("initial_risk") or (entry - float(pos["stop_loss"]))))
                r_multiple = (ltp - entry) / initial_risk
                if not int(pos.get("partial_exit_done") or 0) and r_multiple >= 1.5:
                    meta = json.loads(pos.get("meta_json") or "{}")
                    lot_size = max(1, int(meta.get("lot_size") or 1))
                    half_lots = (int(pos["quantity"]) // lot_size) // 2
                    partial_qty = half_lots * lot_size
                    if partial_qty > 0:
                        with self._connect() as con:
                            con.execute("UPDATE qp_auto_positions SET partial_exit_done=1,updated_at=? WHERE id=? AND partial_exit_done=0", (now_iso(), position_id))
                        try:
                            return self.partial_exit(position_id, adapter, partial_qty)
                        except Exception as partial_error:
                            # Do not repeatedly submit a partial close after an ambiguous broker response.
                            self._set_state(position_id, "CRITICAL_RECOVERY", error=str(partial_error), event="AUTO_PARTIAL_EXIT_RECOVERY", details={"quantity": partial_qty, "ltp": ltp})
                            return {"position": self.get_position(position_id), "error": str(partial_error)}
                    with self._connect() as con:
                        con.execute("UPDATE qp_auto_positions SET partial_exit_done=1,updated_at=? WHERE id=?", (now_iso(), position_id))
                desired_stop = float(pos["stop_loss"])
                if r_multiple >= 1.0:
                    desired_stop = max(desired_stop, entry)
                if r_multiple >= 2.0:
                    desired_stop = max(desired_stop, entry + 0.5 * initial_risk)
                if r_multiple >= 2.5:
                    desired_stop = max(desired_stop, ltp - initial_risk)
                if desired_stop > float(pos["stop_loss"]) + max(0.01, entry * 0.0005) and desired_stop < ltp:
                    try:
                        return self.modify_stop(position_id, adapter, desired_stop)
                    except Exception as trail_error:
                        return {"position": self.get_position(position_id), "warning": f"Automatic trailing update was not confirmed: {str(trail_error)[:250]}"}
        return {"position": self.get_position(position_id)}

    def _set_state(self, position_id: str, status: str, *, error: str | None = None,
                   event: str, details: dict[str, Any]) -> None:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE qp_auto_positions SET status=?,error=?,updated_at=? WHERE id=?",
                        (status, (error or "")[:500] or None, now_iso(), position_id))
            self._event(con, position_id, event, details)
            con.commit()

    def _cancel_protection(self, pos: dict[str, Any], adapter: OrderAdapter) -> None:
        order_id = str(pos.get("stop_order_id") or "")
        if not order_id:
            raise RuntimeError("Open broker position has no recorded protective stop order.")
        adapter.cancel_order(order_id=order_id, variety="STOPLOSS")
        state = self._normalise_order(adapter.order_info(order_id))["status"]
        if state in {"COMPLETE", "COMPLETED", "FILLED"}:
            raise RuntimeError("Protective stop filled while a lifecycle action was being applied; reconcile position before another exit.")
        if state not in {"CANCELLED", "CANCELED", "REJECTED"}:
            raise RuntimeError(f"Protective stop cancellation is not confirmed ({state}); exit action withheld.")

    def _persist_pending_exit(self, position_id: str, pending: dict[str, Any], *, status: str = "EXIT_PENDING") -> None:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT meta_json FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
            if not row:
                raise KeyError("Automatic position disappeared while persisting exit intent.")
            meta = json.loads(row["meta_json"] or "{}")
            meta["pending_exit"] = pending
            con.execute("UPDATE qp_auto_positions SET meta_json=?,status=?,updated_at=? WHERE id=?",
                        (_json(meta), status, now_iso(), position_id))
            self._event(con, position_id, "EXIT_INTENT", {k: v for k, v in pending.items() if k != "tag"} | {"tag_suffix": pending.get("tag", "")[-6:]})
            con.commit()

    def _clear_pending_exit(self, position_id: str, *, status: str, error: str | None = None) -> None:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT meta_json FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
            meta = json.loads(row["meta_json"] or "{}") if row else {}
            meta.pop("pending_exit", None)
            con.execute("UPDATE qp_auto_positions SET meta_json=?,status=?,error=?,updated_at=? WHERE id=?",
                        (_json(meta), status, (error or "")[:500] or None, now_iso(), position_id))
            con.commit()

    def _market_exit(self, position_id: str, pos: dict[str, Any], adapter: OrderAdapter,
                     quantity: int, reason: str) -> dict[str, Any]:
        """Execute an exit through a durable, tagged, restart-safe state machine.

        The pending intent is committed before broker calls. If a response is lost,
        the same tag is looked up; this code never blindly resubmits an ambiguous exit.
        Protection is only removed after the intent is durable and is restored for any
        confirmed residual position before the position returns to OPEN.
        """
        if quantity <= 0 or quantity > int(pos["quantity"]):
            raise ValueError("Exit quantity must be within the confirmed open quantity.")
        meta = json.loads(pos.get("meta_json") or "{}")
        pending = meta.get("pending_exit") if isinstance(meta.get("pending_exit"), dict) else None
        created_here = pending is None
        if pending is None:
            # The per-position sequence makes retries deterministic while keeping a
            # new user/presenter action distinct from a completed earlier action.
            with self._connect() as con:
                sequence = int(con.execute("SELECT COUNT(*) FROM qp_auto_events WHERE position_id=? AND event_type='EXIT_INTENT'", (position_id,)).fetchone()[0]) + 1
            tag = "QPX" + uuid.uuid5(uuid.NAMESPACE_URL, f"{position_id}|{reason}|{quantity}|{sequence}").hex[:12]
            pending = {"tag": tag, "quantity": int(quantity), "reason": str(reason),
                       "stage": "CANCEL_PROTECTION", "order_id": "", "created_at": now_iso()}
            self._persist_pending_exit(position_id, pending)
        else:
            # A retry must match the durable instruction. Never change quantity or
            # reason under a broker order that may already exist.
            if int(pending.get("quantity") or 0) != int(quantity) or str(pending.get("reason") or "") != str(reason):
                raise RuntimeError("A different exit instruction is already pending for this position.")

        stage = str(pending.get("stage") or "CANCEL_PROTECTION")
        if stage == "CANCEL_PROTECTION":
            try:
                self._cancel_protection(pos, adapter)
            except Exception as exc:
                self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Exit intent persisted but protective-stop cancellation was not confirmed: {exc}",
                                event="EXIT_PROTECTION_CANCEL_UNCERTAIN", details={"tag": pending.get("tag"), "error": str(exc)[:300]})
                raise RuntimeError("Exit is paused because protective-stop cancellation could not be reconciled.") from exc
            pending["stage"] = "READY_TO_SUBMIT"
            self._persist_pending_exit(position_id, pending)
            stage = "READY_TO_SUBMIT"

        order_id = str(pending.get("order_id") or "")
        if stage == "READY_TO_SUBMIT":
            # First look up the idempotency tag even on the first call. A prior
            # process may have reached the broker before a local crash.
            try:
                order_id = adapter.find_order_by_tag(str(pending["tag"]))
            except Exception as lookup_error:
                self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Could not reconcile exit tag before submission: {lookup_error}",
                                event="EXIT_TAG_LOOKUP_FAILED", details={"tag": pending.get("tag")})
                raise RuntimeError("Exit tag lookup failed; no duplicate exit was sent.") from lookup_error
            if order_id:
                pending["order_id"] = str(order_id)
                pending["stage"] = "ORDER_SUBMITTED"
                self._persist_pending_exit(position_id, pending)
            elif created_here:
                try:
                    order_id = adapter.place_exit(symbol=pos["symbol"], token=int(pos["token"]),
                                                  quantity=quantity, tag=str(pending["tag"]))
                    if not order_id:
                        raise RuntimeError("Broker returned no exit order ID.")
                    pending["order_id"] = str(order_id)
                    pending["stage"] = "ORDER_SUBMITTED"
                    self._persist_pending_exit(position_id, pending)
                except Exception as submit_error:
                    try:
                        recovered = adapter.find_order_by_tag(str(pending["tag"]))
                    except Exception:
                        recovered = ""
                    if recovered:
                        pending["order_id"] = str(recovered)
                        pending["stage"] = "ORDER_SUBMITTED"
                        self._persist_pending_exit(position_id, pending)
                        order_id = str(recovered)
                    else:
                        self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Exit submission outcome is unknown: {submit_error}",
                                        event="EXIT_SUBMISSION_UNKNOWN", details={"tag": pending.get("tag"), "error": str(submit_error)[:300]})
                        raise RuntimeError("Exit submission outcome is unknown; the durable tag prevents a duplicate order.") from submit_error
            else:
                # Restarted process with a pre-submission intent but no broker match.
                # Do not gamble that the request was never accepted.
                self._set_state(position_id, "CRITICAL_RECOVERY", error="Pending exit tag is absent from broker order history; automatic resubmission was withheld.",
                                event="EXIT_ORDER_TAG_NOT_FOUND", details={"tag": pending.get("tag")})
                raise RuntimeError("Pending exit could not be reconciled from broker history; duplicate submission was withheld.")

        if not order_id:
            order_id = str(pending.get("order_id") or "")
        if not order_id:
            raise RuntimeError("Exit order ID is unavailable after durable reconciliation.")
        try:
            info = self._normalise_order(adapter.order_info(order_id))
        except Exception as info_error:
            self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Exit order status is unknown: {info_error}",
                            event="EXIT_ORDER_STATUS_UNKNOWN", details={"order_id": order_id})
            raise RuntimeError("Exit order status is unknown; the position remains in recovery state.") from info_error
        filled = min(quantity, info["filled_quantity"])
        terminal = info["status"] in TERMINAL_ORDER_STATES
        if not terminal:
            # Cancel an unfilled remainder before placing replacement protection.
            try:
                adapter.cancel_order(order_id=order_id, variety="NORMAL")
                info = self._normalise_order(adapter.order_info(order_id))
                filled = min(quantity, info["filled_quantity"])
                terminal = info["status"] in TERMINAL_ORDER_STATES
            except Exception as cancel_error:
                self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Exit remainder cancellation is unconfirmed: {cancel_error}",
                                event="EXIT_REMAINDER_CANCEL_UNKNOWN", details={"order_id": order_id, "status": info["status"]})
                raise RuntimeError("Exit remainder remains ambiguous; protective stop restoration is paused to prevent an over-exit.") from cancel_error
            if not terminal:
                self._set_state(position_id, "CRITICAL_RECOVERY", error="Exit remainder remained active after cancellation request.",
                                event="EXIT_REMAINDER_STILL_ACTIVE", details={"order_id": order_id, "status": info["status"]})
                raise RuntimeError("Exit remainder is still active; manual broker reconciliation is required.")

        if filled <= 0:
            # The exit was rejected/cancelled without any fill; restore the original
            # protective quantity before returning to OPEN.
            try:
                restore_tag = "QPRB" + position_id[:6] + str(pending["tag"])[-6:]
                replacement = adapter.find_order_by_tag(restore_tag) or adapter.place_stop(
                    symbol=pos["symbol"], token=int(pos["token"]),
                    quantity=int(pos["quantity"]), stop=float(pos["stop_loss"]),
                    tag=restore_tag, tick_size=float(meta.get("tick_size") or 0.05))
                restored = self._normalise_order(adapter.order_info(replacement))
                if restored["status"] not in ACTIVE_STOP_STATES:
                    raise RuntimeError(f"Replacement stop is not active ({restored['status']}).")
                with self._connect() as con:
                    row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
                    self._save_order(con, row, replacement, "PROTECTIVE_SL_RECOVERY", "SELL", int(pos["quantity"]), restored)
                    con.execute("UPDATE qp_auto_positions SET stop_order_id=?,status='OPEN',updated_at=? WHERE id=?",
                                (replacement, now_iso(), position_id))
                    self._event(con, position_id, "EXIT_REJECTED_STOP_RESTORED", {"exit_order_id": order_id, "replacement_stop": replacement})
                self._clear_pending_exit(position_id, status="OPEN")
                raise RuntimeError(f"Exit did not fill ({info['status']}); the original position is still protected.")
            except RuntimeError as restored_error:
                if "original position is still protected" in str(restored_error):
                    raise
                self._set_state(position_id, "CRITICAL_RECOVERY", error=str(restored_error),
                                event="EXIT_REJECTED_STOP_RECOVERY_FAILED", details={"exit_order_id": order_id, "error": str(restored_error)[:300]})
                raise
            except Exception as restore_error:
                self._set_state(position_id, "CRITICAL_RECOVERY", error=str(restore_error),
                                event="EXIT_REJECTED_STOP_RECOVERY_FAILED", details={"exit_order_id": order_id, "error": str(restore_error)[:300]})
                raise RuntimeError("Exit did not fill and protective-stop restoration failed; position entered CRITICAL_RECOVERY.") from restore_error

        fill_price = info["average_price"] or float(pos.get("current_ltp") or pos["entry_price"])
        realised = (fill_price - float(pos["entry_price"])) * filled
        remaining = int(pos["quantity"]) - filled
        replacement_stop = ""
        if remaining > 0:
            try:
                residual_tag = "QPRS" + position_id[:6] + str(pending["tag"])[-6:]
                replacement_stop = adapter.find_order_by_tag(residual_tag) or adapter.place_stop(
                    symbol=pos["symbol"], token=int(pos["token"]), quantity=remaining,
                    stop=float(pos["stop_loss"]), tag=residual_tag,
                    tick_size=float(meta.get("tick_size") or 0.05))
                stop_info = self._normalise_order(adapter.order_info(replacement_stop))
                if stop_info["status"] not in ACTIVE_STOP_STATES:
                    raise RuntimeError(f"Replacement protective stop is not active ({stop_info['status']}).")
            except Exception as stop_error:
                self._set_state(position_id, "CRITICAL_RECOVERY", error=f"Exit filled {filled}; residual {remaining} is unprotected: {stop_error}",
                                event="PROTECTIVE_STOP_RECOVERY_FAILED", details={"exit_order_id": order_id, "filled": filled, "remaining": remaining})
                raise RuntimeError("Partial exit filled but residual position stop could not be verified; CRITICAL_RECOVERY was recorded.") from stop_error
        else:
            stop_info = None
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            current = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
            self._save_order(con, current, order_id, "EXIT_" + str(pending.get("reason") or reason), "SELL", quantity, info)
            if replacement_stop:
                self._save_order(con, current, replacement_stop, "PROTECTIVE_SL", "SELL", remaining, stop_info)
            current_meta = json.loads(current["meta_json"] or "{}")
            current_meta.pop("pending_exit", None)
            status = "OPEN" if remaining else "CLOSED"
            con.execute("""UPDATE qp_auto_positions SET quantity=?,realised_pnl=realised_pnl+?,
                stop_order_id=?,status=?,exit_reason=?,closed_at=?,meta_json=?,updated_at=?,error=NULL WHERE id=?""",
                (remaining, realised, replacement_stop or None, status, str(pending.get("reason") or reason),
                 now_iso() if not remaining else None, _json(current_meta), now_iso(), position_id))
            self._event(con, position_id, "PARTIAL_EXIT" if remaining else "FULL_EXIT",
                        {"reason": pending.get("reason") or reason, "exit_order_id": order_id, "filled_quantity": filled,
                         "fill_price": fill_price, "remaining_quantity": remaining,
                         "realised_pnl": realised, "replacement_stop_order_id": replacement_stop})
            con.commit()
        return {"position": self.get_position(position_id), "exit_order_id": order_id,
                "filled_quantity": filled, "fill_price": fill_price, "remaining_quantity": remaining,
                "realised_pnl": realised}

    def modify_stop(self, position_id: str, adapter: OrderAdapter, new_stop: float) -> dict[str, Any]:
        pos = self.get_position(position_id)
        if not pos or pos["status"] != "OPEN": raise ValueError("Exact open broker position was not found.")
        price = adapter.ltp(symbol=pos["symbol"], token=int(pos["token"]))
        old = float(pos["stop_loss"])
        if not math.isfinite(new_stop) or new_stop <= old or new_stop >= price:
            raise ValueError("A long-position trailing stop must tighten the old stop and remain below fresh LTP.")
        order_id = adapter.modify_stop(order_id=str(pos["stop_order_id"]), symbol=pos["symbol"],
                                       token=int(pos["token"]), quantity=int(pos["quantity"]), stop=float(new_stop),
                                       tick_size=float(json.loads(pos.get("meta_json") or "{}").get("tick_size") or 0.05))
        info = self._normalise_order(adapter.order_info(order_id))
        if info["status"] not in ACTIVE_STOP_STATES:
            raise RuntimeError(f"Broker did not confirm an active modified stop ({info['status']}).")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM qp_auto_positions WHERE id=?", (position_id,)).fetchone()
            self._save_order(con, row, order_id, "PROTECTIVE_SL_MODIFY", "SELL", int(pos["quantity"]), info)
            con.execute("UPDATE qp_auto_positions SET stop_loss=?,updated_at=? WHERE id=?", (new_stop, now_iso(), position_id))
            self._event(con, position_id, "MODIFY_SL", {"old_stop": old, "new_stop": new_stop,
                        "order_id": order_id, "broker_status": info["status"]})
            con.commit()
        return {"position": self.get_position(position_id), "old_stop": old, "new_stop": new_stop}

    def modify_target(self, position_id: str, adapter: OrderAdapter, new_target: float) -> dict[str, Any]:
        pos = self.get_position(position_id)
        if not pos or pos["status"] != "OPEN": raise ValueError("Exact open broker position was not found.")
        ltp = adapter.ltp(symbol=pos["symbol"], token=int(pos["token"]))
        if not math.isfinite(new_target) or new_target <= ltp:
            raise ValueError("New target must be above the fresh broker LTP for a long position.")
        old = float(pos["target"])
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE qp_auto_positions SET target=?,updated_at=? WHERE id=? AND status='OPEN'",
                        (new_target, now_iso(), position_id))
            self._event(con, position_id, "MODIFY_TARGET", {"old_target": old, "new_target": new_target})
            con.commit()
        return {"position": self.get_position(position_id), "old_target": old, "new_target": new_target}

    def partial_exit(self, position_id: str, adapter: OrderAdapter, quantity: int) -> dict[str, Any]:
        pos = self.get_position(position_id)
        if not pos or pos["status"] != "OPEN": raise ValueError("Exact open broker position was not found.")
        quantity = int(quantity)
        lot_size = max(1, int(json.loads(pos["meta_json"] or "{}").get("lot_size") or 1))
        if quantity <= 0 or quantity >= int(pos["quantity"]) or quantity % lot_size:
            raise ValueError("Partial exit must be a positive whole-lot quantity smaller than the confirmed open quantity.")
        return self._market_exit(position_id, pos, adapter, quantity, "PRESENTER_PARTIAL")

    def full_exit(self, position_id: str, adapter: OrderAdapter, reason: str = "PRESENTER_FULL") -> dict[str, Any]:
        pos = self.get_position(position_id)
        if not pos or pos["status"] != "OPEN": raise ValueError("Exact open broker position was not found.")
        return self._market_exit(position_id, pos, adapter, int(pos["quantity"]), reason)

    def reconcile_all(self, adapters: dict[str, OrderAdapter]) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute("SELECT id,broker FROM qp_auto_positions WHERE status IN ('ENTRY_PENDING','ENTRY_UNKNOWN','EXIT_PENDING','OPEN','CRITICAL_RECOVERY') ORDER BY updated_at LIMIT 60").fetchall()
        results = []
        for row in rows:
            adapter = adapters.get(str(row["broker"]))
            if not adapter: continue
            try: results.append(self.reconcile_position(str(row["id"]), adapter))
            except Exception as exc:
                self._set_state(str(row["id"]), "CRITICAL_RECOVERY", error=f"{type(exc).__name__}: {str(exc)[:400]}",
                                event="RECONCILIATION_ERROR", details={"error": str(exc)[:400]})
                results.append({"position_id": row["id"], "error": str(exc)[:400]})
        return results


    def find_open_for_stream(self, *, session_id: str, mode: str, broker: str, underlying: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM qp_auto_positions WHERE session_id=? AND mode=? AND broker=? AND status IN ('OPEN','ENTRY_PENDING','ENTRY_UNKNOWN','CRITICAL_RECOVERY')"
        params: list[Any] = [session_id, mode.upper(), broker.upper()]
        if underlying:
            query += " AND underlying=?"
            params.append(underlying.upper())
        query += " ORDER BY updated_at DESC"
        with self._connect() as con:
            return [dict(row) for row in con.execute(query, tuple(params)).fetchall()]

    def has_critical_recovery(self) -> bool:
        with self._connect() as con:
            row = con.execute("SELECT 1 FROM qp_auto_positions WHERE status='CRITICAL_RECOVERY' LIMIT 1").fetchone()
            return bool(row)

    def list_positions(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute("SELECT * FROM qp_auto_positions ORDER BY updated_at DESC LIMIT ?", (max(1, min(500, limit)),)).fetchall()
            out = []
            for row in rows:
                item = dict(row)
                item["events"] = [dict(x) for x in con.execute("SELECT event_type,details_json,created_at FROM qp_auto_events WHERE position_id=? ORDER BY id DESC LIMIT 30", (item["id"],)).fetchall()]
                for event in item["events"]: event["details"] = json.loads(event.pop("details_json") or "{}")
                item["orders"] = [dict(x) for x in con.execute("SELECT * FROM qp_auto_orders WHERE position_id=? ORDER BY created_at", (item["id"],)).fetchall()]
                out.append(item)
            return out
