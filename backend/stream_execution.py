"""Pure validation and risk helpers for QUANT PILOT stream-driven execution."""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any


def validate_stream_candidate(
    *,
    decision: str,
    confidence: int,
    signal: dict[str, Any],
    selected_underlying: str,
    source_asset: str,
    missing_fields: list[str] | None = None,
    contradictions: list[str] | None = None,
    minimum_confidence: int = 90,
) -> dict[str, Any]:
    """Fail closed unless the reviewer produced a complete, matching BUY call."""
    if decision != "REVIEW_SIGNAL":
        return {"valid": False, "reason": f"AI decision is {decision or 'UNKNOWN'}, not REVIEW_SIGNAL."}
    if int(confidence or 0) < minimum_confidence:
        return {"valid": False, "reason": f"Reading confidence is below {minimum_confidence}%."}
    if source_asset.strip().upper() != selected_underlying.strip().upper():
        return {"valid": False, "reason": "Source asset does not match the selected underlying."}
    if missing_fields:
        return {"valid": False, "reason": "Signal has missing fields: " + ", ".join(map(str, missing_fields[:8]))}
    if contradictions:
        return {"valid": False, "reason": "The reviewer reported contradictory evidence."}
    if not isinstance(signal, dict):
        return {"valid": False, "reason": "Signal payload is not an object."}
    if str(signal.get("underlying") or "").upper() != selected_underlying.strip().upper():
        return {"valid": False, "reason": "Signal underlying does not match the selected market."}
    if signal.get("direction") != "BUY" or signal.get("option_type") not in {"CE", "PE"}:
        return {"valid": False, "reason": "Only long BUY CE / BUY PE signals are supported."}
    try:
        strike = float(signal["strike"])
        entry = float(signal["entry"])
        stop = float(signal["stop_loss"])
        target = float(signal["target"])
    except (KeyError, TypeError, ValueError):
        return {"valid": False, "reason": "Strike, entry, stop-loss and target must all be numeric."}
    if not all(math.isfinite(x) and x > 0 for x in (strike, entry, stop, target)):
        return {"valid": False, "reason": "Signal contains a non-positive or non-finite price."}
    if not stop < entry < target:
        return {"valid": False, "reason": "Long-option prices must satisfy stop-loss < entry < target."}
    return {"valid": True, "reason": "Candidate passed structural checks.", "strike": strike,
            "entry": entry, "stop_loss": stop, "target": target}


def calculate_quantity(
    *, entry: float, stop_loss: float, lot_size: int, max_risk: float,
    costs: float = 0.0, requested_lots: int = 1,
) -> dict[str, Any]:
    """Size whole lots under the configured rupee stop-risk ceiling."""
    if not all(math.isfinite(float(x)) for x in (entry, stop_loss, max_risk, costs)):
        raise ValueError("Risk inputs must be finite numbers.")
    if entry <= stop_loss or stop_loss <= 0 or entry <= 0:
        raise ValueError("Entry must be above a positive stop-loss.")
    if lot_size <= 0 or requested_lots <= 0 or max_risk <= 0 or costs < 0:
        raise ValueError("Lot size, requested lots and max risk must be positive; costs cannot be negative.")
    per_lot = (entry - stop_loss) * int(lot_size)
    affordable_budget = max(0.0, float(max_risk) - float(costs))
    affordable = int(affordable_budget // per_lot) if per_lot > 0 else 0
    lots = min(int(requested_lots), affordable)
    quantity = lots * int(lot_size)
    estimated_risk = (entry - stop_loss) * quantity + float(costs)
    return {"lots": lots, "quantity": quantity, "estimated_risk": estimated_risk,
            "allowed": lots >= 1 and estimated_risk <= float(max_risk)}


def make_signal_key(signal: dict[str, Any], broker: str) -> str:
    """Stable key used to stop repeated reviews opening the same paper trade."""
    fields = {
        "broker": str(broker).upper(),
        "underlying": str(signal.get("underlying") or "").upper(),
        "option_type": str(signal.get("option_type") or "").upper(),
        "strike": float(signal.get("strike") or 0),
        "entry": round(float(signal.get("entry") or 0), 2),
        "stop_loss": round(float(signal.get("stop_loss") or 0), 2),
        "target": round(float(signal.get("target") or 0), 2),
    }
    raw = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
