"""Evidence-fusion and DEMO-only trade lifecycle for chart/audio livestreams.

This module deliberately does not call a broker. It converts timestamped visual
and transcript evidence into idempotent adapter intents; broker adapters must
re-check live quotes, account mode, lot size and risk before acting.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import math
import re
import time
from typing import Any


class TradeState(str, Enum):
    WATCHING = "WATCHING"
    READY = "READY"
    ENTERED = "ENTERED"
    BREAKEVEN = "BREAKEVEN"
    TRAILING = "TRAILING"
    PARTIAL = "PARTIAL"
    CLOSED = "CLOSED"
    BLOCKED = "BLOCKED"


class Intent(str, Enum):
    NONE = "NONE"
    ENTER = "ENTER"
    MOVE_SL = "MOVE_SL"
    PARTIAL_EXIT = "PARTIAL_EXIT"
    FULL_EXIT = "FULL_EXIT"
    CANCEL = "CANCEL"


@dataclass
class ChartEvidence:
    timestamp: float
    chart_kind: str                 # INDEX, OPTION, MT5
    symbol: str                     # NIFTY, BANKNIFTY, exact CE/PE symbol, or MT5 symbol
    direction: str                  # BUY or SELL
    entry: float | None             # price at first edge of coloured zone
    stop_loss: float | None         # red zone boundary
    target: float | None            # green zone boundary
    confidence: float
    zone_id: str = ""
    visible: bool = True
    scale_calibrated: bool = False  # axis/ticks mapped to actual price units
    contract: str = ""              # exact option contract when chart_kind=OPTION
    evidence: str = ""


@dataclass
class AudioEvidence:
    timestamp: float
    text: str
    confidence: float = 0.0


@dataclass
class TradeIntent:
    intent: Intent
    trade_id: str
    symbol: str
    direction: str
    reason: str
    stop_loss: float | None = None
    target: float | None = None
    fraction: float | None = None
    idempotency_key: str = ""
    mode: str = "DEMO"


@dataclass
class TradeSession:
    trade_id: str
    market: str
    underlying: str
    symbol: str
    direction: str
    entry: float
    stop_loss: float
    target: float
    state: TradeState = TradeState.READY
    last_event_at: float = 0.0
    last_sl: float = 0.0
    partial_fraction: float = 0.0
    processed_keys: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)


class MultimodalTradeEngine:
    """Correlates index + option chart evidence and ongoing spoken management."""
    def __init__(self, *, mode: str = "DEMO", max_evidence_age: float = 5.0,
                 min_confidence: float = 90.0, max_entry_spread_pct: float = 2.0):
        self.mode = mode.upper()
        self.max_evidence_age = max_evidence_age
        self.min_confidence = min_confidence
        self.max_entry_spread_pct = max_entry_spread_pct
        self.index: dict[str, ChartEvidence] = {}
        self.options: dict[str, ChartEvidence] = {}
        self.mt5: dict[str, ChartEvidence] = {}
        self.session: TradeSession | None = None
        self.intents: list[TradeIntent] = []
        self.pending_intents: dict[str, TradeIntent] = {}

    @staticmethod
    def _valid_prices(ev: ChartEvidence) -> bool:
        vals = (ev.entry, ev.stop_loss, ev.target)
        if any(v is None or not math.isfinite(float(v)) or float(v) <= 0 for v in vals):
            return False
        e, s, t = map(float, vals)
        return s < e < t if ev.direction.upper() == "BUY" else t < e < s if ev.direction.upper() == "SELL" else False

    @staticmethod
    def _key(*parts: Any) -> str:
        raw = "|".join(str(x) for x in parts)
        return hashlib.sha256(raw.encode()).hexdigest()[:24]

    def observe_chart(self, ev: ChartEvidence, *, now: float | None = None) -> TradeIntent | None:
        now = time.time() if now is None else now
        kind = ev.chart_kind.upper()
        if kind not in {"INDEX", "OPTION", "MT5"}:
            return None
        store = self.index if kind == "INDEX" else self.options if kind == "OPTION" else self.mt5
        store[ev.symbol.upper()] = ev
        if not ev.visible or now - ev.timestamp > self.max_evidence_age:
            return None
        if ev.confidence < self.min_confidence or not ev.scale_calibrated or not self._valid_prices(ev):
            return None
        if kind == "MT5":
            return self._open_from_single(ev, market="MT5", underlying=ev.symbol.upper(), now=now)
        if kind != "OPTION":
            return None
        # An option trade is never inferred from index prices. Require fresh,
        # directionally consistent index context and a separately calibrated CE/PE chart.
        underlying = self._option_underlying(ev.contract or ev.symbol)
        idx = self.index.get(underlying)
        if not idx or now - idx.timestamp > self.max_evidence_age:
            return None
        if idx.confidence < self.min_confidence or idx.direction.upper() != ev.direction.upper():
            return None
        if not idx.visible:
            return None
        return self._open_from_single(ev, market="NSE_OPTIONS", underlying=underlying, now=now)

    @staticmethod
    def _option_underlying(contract: str) -> str:
        s = contract.upper().replace(" ", "")
        if "BANKNIFTY" in s:
            return "BANKNIFTY"
        if "NIFTY" in s:
            return "NIFTY"
        return ""

    def _open_from_single(self, ev: ChartEvidence, *, market: str, underlying: str, now: float) -> TradeIntent | None:
        if not underlying or self.session and self.session.state not in {TradeState.CLOSED, TradeState.BLOCKED}:
            return None
        if self.mode != "DEMO":
            return self._emit(Intent.CANCEL, "", ev.symbol, ev.direction, "Non-DEMO mode hard blocked")
        trade_id = self._key(market, ev.symbol, ev.zone_id, ev.timestamp)
        self.session = TradeSession(trade_id, market, underlying, ev.symbol.upper(), ev.direction.upper(),
                                    float(ev.entry), float(ev.stop_loss), float(ev.target),
                                    last_event_at=now, last_sl=float(ev.stop_loss),
                                    notes=["Entry proposed at first edge of calibrated coloured zone."])
        self.session.state = TradeState.READY
        return self._emit(Intent.ENTER, trade_id, ev.symbol, ev.direction,
                          "Both chart contexts agree; broker adapter must validate fresh quote and risk.",
                          float(ev.stop_loss), float(ev.target))

    def observe_audio(self, ev: AudioEvidence, *, now: float | None = None) -> TradeIntent | None:
        now = time.time() if now is None else now
        s = self.session
        if not s or s.state in {TradeState.CLOSED, TradeState.BLOCKED} or now - ev.timestamp > 30:
            return None
        text = re.sub(r"\s+", " ", ev.text.lower())
        # Only management instructions for the currently open position are acted on.
        if any(x in text for x in ("exit full", "close full", "square off", "exit all", "close the trade")):
            return self._emit(Intent.FULL_EXIT, s.trade_id, s.symbol, s.direction, "Presenter audio requested full exit")
        if any(x in text for x in ("partial book", "book partial", "book half", "book 50", "partial profit")):
            return self._emit(Intent.PARTIAL_EXIT, s.trade_id, s.symbol, s.direction,
                              "Presenter audio requested partial booking", fraction=0.5)
        if any(x in text for x in ("cost to cost", "cost-to-cost", "sl to entry", "stop to entry", "break even", "breakeven")):
            return self._emit(Intent.MOVE_SL, s.trade_id, s.symbol, s.direction,
                              "Presenter audio requested SL at entry", stop_loss=s.entry)
        if any(x in text for x in ("trail sl", "trail the stop", "trail stop", "trailing stop")):
            # Do not invent a trailing distance/price. Ask for a fresh calibrated
            # chart observation; this event records the requested trailing mode only.
            s.notes.append("Trailing requested; awaiting a fresh calibrated chart/broker price.")
            return self._emit(Intent.MOVE_SL, s.trade_id, s.symbol, s.direction,
                              "Trailing requested; no guessed SL price; adapter must derive from fresh quote/rule")
        return None

    def broker_update(self, *, status: str, fill_price: float | None = None,
                      confirmed: bool = False, intent_key: str = "",
                      confirmed_stop_loss: float | None = None) -> None:
        """Apply a broker-confirmed transition; submitted/queued is not a fill."""
        if not self.session or not confirmed:
            return
        s = self.session
        pending = self.pending_intents.pop(intent_key, None) if intent_key else None
        action = pending.intent if pending else None
        status = status.upper()
        if action == Intent.ENTER and status in {"FILLED", "EXECUTED", "OPEN"}:
            s.state = TradeState.ENTERED
            if fill_price and math.isfinite(fill_price) and fill_price > 0:
                s.notes.append(f"Broker-confirmed fill: {fill_price}")
        elif action == Intent.MOVE_SL and status in {"MODIFIED", "CONFIRMED", "DONE"}:
            new_sl = confirmed_stop_loss if confirmed_stop_loss is not None else pending.stop_loss
            if new_sl is not None:
                s.last_sl = float(new_sl)
                s.state = TradeState.BREAKEVEN if math.isclose(s.last_sl, s.entry) else TradeState.TRAILING
        elif action == Intent.PARTIAL_EXIT and status in {"PARTIAL", "PARTIALLY_CLOSED", "DONE"}:
            s.state = TradeState.PARTIAL
        elif action == Intent.FULL_EXIT and status in {"CLOSED", "EXITED", "DONE"}:
            s.state = TradeState.CLOSED

    def _emit(self, intent: Intent, trade_id: str, symbol: str, direction: str, reason: str,
              stop_loss: float | None = None, target: float | None = None,
              fraction: float | None = None) -> TradeIntent:
        s = self.session
        key = self._key(trade_id, intent.value, stop_loss, target, fraction, reason)
        if s and key in s.processed_keys:
            return TradeIntent(Intent.NONE, trade_id, symbol.upper(), direction.upper(), "Duplicate event suppressed", idempotency_key=key)
        if s:
            s.processed_keys.add(key)
            s.last_event_at = time.time()
            if intent == Intent.MOVE_SL and stop_loss is not None:
                # Tighten-only: validate against last broker-confirmed SL.
                improves = stop_loss >= s.last_sl if s.direction == "BUY" else stop_loss <= s.last_sl
                if not improves:
                    return TradeIntent(Intent.NONE, trade_id, symbol.upper(), direction.upper(), "Rejected: SL would widen risk", idempotency_key=key)
        out = TradeIntent(intent, trade_id, symbol.upper(), direction.upper(), reason,
                          stop_loss, target, fraction, key, "DEMO")
        self.intents.append(out)
        if s and intent != Intent.NONE:
            self.pending_intents[key] = out
        return out

    def snapshot(self) -> dict[str, Any]:
        if not self.session:
            return {"state": TradeState.WATCHING.value, "mode": self.mode, "active_trade": None}
        data = asdict(self.session)
        data["state"] = self.session.state.value
        data["processed_keys"] = sorted(self.session.processed_keys)
        return {"state": self.session.state.value, "mode": self.mode, "active_trade": data}
