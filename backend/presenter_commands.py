"""Fail-closed validation for AI-extracted presenter instructions.

This module does not execute trades or access broker APIs.
"""
from __future__ import annotations

import math
from typing import Any


COMMAND_TYPES = {
    "ENTRY",
    "MODIFY_SL",
    "MODIFY_TARGET",
    "PARTIAL_EXIT",
    "FULL_EXIT",
    "CANCEL",
    "COMMENTARY",
    "UNKNOWN",
}


def _positive_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        number = float(value)
        return math.isfinite(number) and number > 0
    except (TypeError, ValueError):
        return False


def validate_presenter_instruction(
    instruction: dict[str, Any],
    *,
    selected_underlying: str,
    source_asset: str,
    open_positions: list[dict[str, Any]] | None = None,
    open_instruction_ids: list[str] | None = None,
    minimum_confidence: int = 90,
) -> dict[str, Any]:
    """Validate an extracted instruction; never executes it."""

    def reject(reason: str) -> dict[str, Any]:
        return {"valid": False, "status": "WAIT", "reason": reason}

    if not isinstance(instruction, dict):
        return reject("Instruction must be a JSON object.")

    event_id = str(instruction.get("event_id") or "").strip()
    transcript = str(instruction.get("transcript") or "").strip()
    command = str(instruction.get("command_type") or "").upper().strip()

    if not event_id:
        return reject("Missing stable event_id.")
    if not transcript:
        return reject("Missing original presenter transcript.")
    if command not in COMMAND_TYPES:
        return reject("Unknown command type.")

    try:
        confidence = int(instruction.get("confidence", 0))
    except (TypeError, ValueError):
        return reject("Invalid confidence value.")

    if not 0 <= confidence <= 100 or confidence < minimum_confidence:
        return reject(f"Confidence must be at least {minimum_confidence}%.")
    if instruction.get("explicit") is not True:
        return reject("Presenter instruction is not explicitly stated.")
    if instruction.get("is_current") is not True:
        return reject("Statement is not confirmed as a current instruction.")
    if instruction.get("ambiguous") is True:
        return reject("Ambiguous presenter instruction.")
    if instruction.get("contradictions"):
        return reject("Conflicting voice, chart or instruction evidence.")

    underlying = str(instruction.get("underlying") or "").upper().strip()
    if underlying != selected_underlying.upper().strip():
        return reject("Instruction underlying does not match selected market.")
    if source_asset.upper().strip() != selected_underlying.upper().strip():
        return reject("Stream source asset does not match selected market.")

    if command in {"COMMENTARY", "UNKNOWN"}:
        return reject("This is not an executable trading instruction.")

    positions = open_positions or []
    position_id = str(instruction.get("target_trade_id") or "").strip()
    position = next(
        (p for p in positions if str(p.get("id")) == position_id),
        None,
    )

    if command == "ENTRY":
        if str(instruction.get("direction") or "").upper() != "BUY":
            return reject("Only an explicit BUY-to-open instruction is supported.")
        if instruction.get("option_type") not in {"CE", "PE"}:
            return reject("Entry must specify CE or PE.")
        for field in ("strike", "entry", "stop_loss", "target"):
            if not _positive_number(instruction.get(field)):
                return reject(f"Entry is missing a valid {field}.")
        strike = float(instruction["strike"])
        entry = float(instruction["entry"])
        stop = float(instruction["stop_loss"])
        target = float(instruction["target"])
        if not stop < entry < target:
            return reject("Long-option prices must satisfy SL < entry < target.")
        return {"valid": True, "status": "VALIDATED", "command_type": command}

    if command == "CANCEL":
        target_id = str(instruction.get("target_instruction_id") or "").strip()
        if not target_id:
            return reject("Cancellation must identify a pending instruction.")
        if target_id not in (open_instruction_ids or []):
            return reject("Target instruction is not a known pending instruction.")
        return {"valid": True, "status": "VALIDATED", "command_type": command}

    if command in {"MODIFY_SL", "MODIFY_TARGET", "PARTIAL_EXIT", "FULL_EXIT"}:
        if position is None:
            return reject("Instruction does not identify an existing open position.")

    if command in {"MODIFY_SL", "MODIFY_TARGET"}:
        price = instruction.get("new_price")
        if not _positive_number(price):
            return reject("Modification requires an explicit valid new_price.")
        current = position.get("current_ltp")
        if not _positive_number(current):
            return reject("Cannot validate modification without a fresh current price.")
        price = float(price)
        current = float(current)
        if command == "MODIFY_SL":
            if price >= current:
                return reject("New stop-loss must be below current price for a long option.")
            old_stop = position.get("stop_loss")
            if not _positive_number(old_stop):
                return reject("Existing stop-loss is unavailable; cannot verify risk reduction.")
            if price < float(old_stop):
                return reject("Stop-loss cannot be loosened; the new SL must not be below the existing SL.")
        if command == "MODIFY_TARGET" and price <= current:
            return reject("New target must be above current price for a long option.")
        return {"valid": True, "status": "VALIDATED", "command_type": command}

    if command == "PARTIAL_EXIT":
        quantity = instruction.get("quantity")
        lot_size = position.get("lot_size")
        remaining = position.get("quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return reject("Partial exit requires an explicit whole-number quantity.")
        if not isinstance(lot_size, int) or lot_size <= 0:
            return reject("Position lot size is unavailable.")
        if not isinstance(remaining, int) or quantity >= remaining:
            return reject("Partial exit quantity must be less than remaining quantity.")
        if quantity % lot_size:
            return reject("Partial exit quantity must be a whole number of lots.")
        return {"valid": True, "status": "VALIDATED", "command_type": command}

    if command == "FULL_EXIT":
        return {"valid": True, "status": "VALIDATED", "command_type": command}

    return reject("Instruction was not validated.")
