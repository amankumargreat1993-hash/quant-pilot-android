"""Visual evidence contracts for presenter-driven trade decisions.

The visual model may learn a stream's screen layout, but a remembered layout is
never a source of prices. Every live price/SL/TP used for an entry must be tied
to a fresh frame from that same stream.
"""
from __future__ import annotations

import math
import re
import base64
import binascii
import time
from typing import Any

LAYOUT_TYPES = {
    "TRADINGVIEW_CHART", "MT5_CHART", "BROKER_OPTION_CHAIN", "ANNOTATED_RISK_REWARD",
    "MULTI_PANEL_DASHBOARD", "EXCEL_OR_TRADE_LOG", "PRESENTER_OVERLAY", "MIXED", "UNKNOWN",
}
SIGNAL_PRESENTATION_TYPES = {
    "PRICE_LABELS", "COLOURED_ZONES", "ORDER_PANEL", "TRADE_CARD", "SPREADSHEET_ROWS",
    "CHART_ANNOTATIONS", "SPOKEN_ONLY", "MIXED", "UNKNOWN",
}


def _clean_text(value: Any, limit: int = 280) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def normalize_visual_profile(value: Any) -> dict[str, Any]:
    """Sanitize reusable per-channel layout hints; drop all price-like values."""
    if not isinstance(value, dict):
        return {}
    layout = str(value.get("layout_type") or "UNKNOWN").upper()
    if layout not in LAYOUT_TYPES:
        layout = "UNKNOWN"
    display = str(value.get("signal_presentation") or "UNKNOWN").upper()
    if display not in SIGNAL_PRESENTATION_TYPES:
        display = "UNKNOWN"
    panels = []
    for item in (value.get("panels") if isinstance(value.get("panels"), list) else [])[:8]:
        if not isinstance(item, dict):
            continue
        panels.append({
            "role": _clean_text(item.get("role"), 80),
            "asset_label": _clean_text(item.get("asset_label"), 40),
            "timeframe_label": _clean_text(item.get("timeframe_label"), 24),
            "location": _clean_text(item.get("location"), 100),
        })
    cues = []
    for item in (value.get("stable_visual_cues") if isinstance(value.get("stable_visual_cues"), list) else [])[:10]:
        cue = _clean_text(item, 180)
        # Stored profiles are layout-only. Never persist numeric values as profile cues.
        if cue and not re.search(r"(?<![A-Za-z])\d+(?:[.,]\d+)?", cue):
            cues.append(cue)
    try:
        confidence = max(0, min(100, int(value.get("profile_confidence") or 0)))
    except (TypeError, ValueError):
        confidence = 0
    return {
        "layout_type": layout,
        "signal_presentation": display,
        "platform_label": _clean_text(value.get("platform_label"), 80),
        "panels": panels,
        "stable_visual_cues": cues,
        "colour_semantics_explicit": value.get("colour_semantics_explicit") is True,
        "profile_confidence": confidence,
    }


def prepare_visual_frames(value: Any, fallback_data_url: str | None = None, *, now_ms: int | None = None, max_frames: int = 4) -> list[dict[str, Any]]:
    """Validate and time-order recent frame evidence supplied by an ingest worker.

    Timestamps are supplied by the worker, but image bytes and age are validated
    server-side. Frames older than 20 seconds are discarded. This deliberately
    fails closed rather than allowing old price panels to authorize a new call.
    """
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    raw_items = value if isinstance(value, list) else []
    if not raw_items and fallback_data_url:
        raw_items = [{"captured_at_unix_ms": now, "image_data_url": fallback_data_url}]
    accepted: list[dict[str, Any]] = []
    total_bytes = 0
    for item in raw_items[-max_frames:]:
        if not isinstance(item, dict):
            continue
        try:
            captured = int(item.get("captured_at_unix_ms"))
        except (TypeError, ValueError):
            continue
        age = (now - captured) / 1000.0
        if not math.isfinite(age) or age < -2 or age > 20:
            continue
        data_url = str(item.get("image_data_url") or "")
        match = re.fullmatch(r"data:image/(jpeg|jpg|png|webp);base64,([A-Za-z0-9+/=]+)", data_url)
        if not match:
            continue
        try:
            decoded = base64.b64decode(match.group(2), validate=True)
        except (binascii.Error, ValueError):
            continue
        if not decoded or len(decoded) > 1_350_000:
            continue
        total_bytes += len(decoded)
        if total_bytes > 4_500_000:
            break
        accepted.append({
            "captured_at_unix_ms": captured,
            "frame_age_seconds": round(max(0.0, age), 2),
            "image_data_url": data_url,
        })
    accepted.sort(key=lambda frame: frame["captured_at_unix_ms"])
    return accepted


def normalize_field_evidence(value: Any, frames: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Accept only model citations to an actual frame index supplied in this request."""
    if not isinstance(value, dict):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for key, item in value.items():
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "").upper()
        try:
            confidence = max(0, min(100, int(item.get("confidence") or 0)))
            frame_index = int(item.get("frame_index"))
        except (TypeError, ValueError):
            continue
        if frames is not None:
            if source != "FRAME" or frame_index < 0 or frame_index >= len(frames):
                continue
            # Current executable values must be visible in the newest frame.
            # Earlier frames are useful for layout/transition understanding, but
            # may contain an obsolete entry, SL or target.
            current_value_fields = {
                "underlying", "symbol", "direction", "option_type", "strike",
                "entry", "entry_price", "stop_loss", "sl", "target", "tp",
            }
            if str(key).strip().lower() in current_value_fields and frame_index != len(frames) - 1:
                continue
            frame_age = float(frames[frame_index]["frame_age_seconds"])
            frame_timestamp = int(frames[frame_index]["captured_at_unix_ms"])
        else:
            try:
                frame_age = float(item.get("frame_age_seconds") or 0)
                frame_timestamp = int(item.get("captured_at_unix_ms") or 0)
            except (TypeError, ValueError):
                continue
        evidence = _clean_text(item.get("evidence"), 300)
        observed_value = _clean_text(item.get("observed_value"), 80)
        if source != "FRAME" or not math.isfinite(frame_age) or frame_age < 0 or frame_age > 20 or confidence < 70 or len(evidence) < 4 or not observed_value:
            continue
        result[str(key).strip().lower()] = {
            "source": "FRAME", "confidence": confidence,
            "frame_index": frame_index, "frame_age_seconds": round(frame_age, 2),
            "captured_at_unix_ms": frame_timestamp, "observed_value": observed_value,
            "evidence": evidence,
        }
    return result


def same_broadcast(expected: Any, observed: Any, *, required: bool = False) -> bool:
    """Prevent an audio segment from using a previous/next YouTube broadcast's frames."""
    expected_id = _clean_text(expected, 128)
    observed_id = _clean_text(observed, 128)
    if not expected_id:
        return not required
    return bool(observed_id and expected_id == observed_id)


def _numeric_observation(value: Any) -> float | None:
    text = str(value or "").replace(",", "").replace("₹", "").replace("$", "").replace("€", "")
    matches = re.findall(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?", text)
    if len(matches) != 1:
        return None
    try:
        number = float(matches[0])
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def validate_signal_field_evidence(signal: Any, field_evidence: Any, market_type: str) -> tuple[list[str], list[str]]:
    """Compare the model's extracted value to its literal frame-cited observation."""
    if not isinstance(signal, dict):
        return list(required_visual_fields(market_type)), []
    evidence = normalize_field_evidence(field_evidence)
    aliases = {"entry": ("entry", "entry_price"), "stop_loss": ("stop_loss", "sl"),
               "target": ("target", "tp"), "option_type": ("option_type", "option")}
    numeric_fields = {"strike", "entry", "stop_loss", "target"}
    missing: list[str] = []
    contradictions: list[str] = []
    for field in required_visual_fields(market_type):
        evidence_key = next((name for name in aliases.get(field, (field,)) if name in evidence), None)
        if evidence_key is None:
            missing.append(field)
            continue
        observed = evidence[evidence_key].get("observed_value")
        expected = signal.get(field)
        if expected in (None, ""):
            missing.append(field)
            continue
        if field in numeric_fields:
            actual_number = _numeric_observation(observed)
            try:
                expected_number = float(expected)
            except (TypeError, ValueError):
                expected_number = math.nan
            if actual_number is None or not math.isfinite(expected_number):
                contradictions.append(f"Frame observation for {field} is not a single readable numeric value.")
            else:
                tolerance = 0.5 if field == "strike" else max(0.05, abs(expected_number) * 0.001)
                if abs(actual_number - expected_number) > tolerance:
                    contradictions.append(f"Model {field} does not match the literal frame observation ({observed}).")
        else:
            actual_text = re.sub(r"\s+", "", str(observed or "")).upper()
            expected_text = re.sub(r"\s+", "", str(expected or "")).upper()
            if field == "option_type":
                actual_text = {"CALL": "CE", "PUT": "PE", "CALL OPTION": "CE", "PUT OPTION": "PE"}.get(actual_text, actual_text)
            if actual_text != expected_text:
                contradictions.append(f"Model {field} does not match the literal frame observation ({observed}).")
    return sorted(set(missing)), contradictions


def required_visual_fields(market_type: str) -> tuple[str, ...]:
    if str(market_type).upper() == "NSE_OPTIONS":
        return ("underlying", "direction", "option_type", "strike", "entry", "stop_loss", "target")
    if str(market_type).upper() == "MT5":
        return ("symbol", "direction", "entry", "stop_loss", "target")
    return ()


def missing_visual_fields(field_evidence: Any, market_type: str) -> list[str]:
    evidence = normalize_field_evidence(field_evidence)
    missing = []
    aliases = {"entry": ("entry", "entry_price"), "stop_loss": ("stop_loss", "sl"),
               "target": ("target", "tp"), "option_type": ("option_type", "option")}
    for field in required_visual_fields(market_type):
        names = aliases.get(field, (field,))
        if not any(name in evidence for name in names):
            missing.append(field)
    return missing


def build_visual_profile_instruction(profile: Any) -> str:
    clean = normalize_visual_profile(profile)
    if not clean:
        return "No saved layout profile. Identify the layout and evidence locations afresh from these frames."
    # Only stable screen-layout metadata is passed forward. Numeric quote/trade values are excluded.
    import json
    return (
        "Previously observed layout hints for THIS stream only (layout hints, never price data): "
        + json.dumps(clean, ensure_ascii=False, sort_keys=True)
        + ". Re-check every cue against the current frames; a changed layout overrides this hint."
    )
