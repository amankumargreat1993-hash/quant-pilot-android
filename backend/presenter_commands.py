"""Presenter command extraction and fail-closed validation for QUANT PILOT.

The AI model is an extractor only. Its output is untrusted and is independently
validated against the exact transcript, selected market and supported command
semantics before it may enter the persistent instruction ledger.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

import httpx

COMMAND_TYPES = {
    "ENTRY", "MODIFY_SL", "MODIFY_TARGET", "PARTIAL_EXIT", "FULL_EXIT",
    "CANCEL", "COMMENTARY", "HISTORICAL", "HYPOTHETICAL", "UNKNOWN",
}

# Conservative lexical context checks supplement, but never replace, the model
# classification. False positives lead to WAIT; they must not create trades.
_HISTORICAL_OR_HYPOTHETICAL = re.compile(
    r"\b(example|suppose|hypothetical|backtest|historical|history|yesterday|last\s+week|"
    r"last\s+month|previous\s+trade|old\s+trade|recap|would\s+have|could\s+have|"
    r"might\s+have|if\s+we|if\s+i|maan\s+lo|socho|kal|pichhle|pichla|purana|"
    r"pehle\s+wala|demo\s+example)\b",
    re.IGNORECASE,
)
_NEGATED_ENTRY = re.compile(
    r"\b(don't\s+buy|do\s+not\s+buy|not\s+buy|avoid\s+buy|no\s+buy|"
    r"mat\s+lo|mat\s+kharido|abhi\s+mat|buy\s+mat)\b",
    re.IGNORECASE,
)
_COMMAND_CUES = re.compile(
    r"\b(buy|sell|long|short|entry|enter|exit|close|square\s*off|stop\s*loss|sl|"
    r"target|tgt|modify|move|trail|book|partial|half|cancel|withdraw|again|fresh)\b|"
    r"खरीद|बेच|निकाल|बुक|रद्द|आधा|लक्ष्य|स्टॉप",
    re.IGNORECASE,
)


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = re.sub(r"[^\w\s.]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def looks_like_presenter_command(transcript: str) -> bool:
    """Cheap prefilter; a false result means no LLM call and no execution."""
    clean = str(transcript or "").strip()
    return len(clean) >= 8 and bool(_COMMAND_CUES.search(clean))


def make_segment_id(session_id: str, sequence: int, received_at_unix_ms: int, text: str) -> str:
    """Create a stable server-verifiable identifier for one ingested speech event."""
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{8,80}", str(session_id or "")):
        raise ValueError("Invalid session_id for transcript identity.")
    if int(sequence) < 1 or int(received_at_unix_ms) <= 0:
        raise ValueError("Transcript sequence and receive timestamp must be positive.")
    raw = f"{session_id}|{int(sequence)}|{int(received_at_unix_ms)}|{normalize_text(text)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def command_fingerprint(command: dict[str, Any]) -> str:
    keys = (
        "market_type", "source_asset", "command_type", "underlying", "direction",
        "option_type", "strike", "entry_price", "stop_loss", "target",
        "target_trade_id", "quantity", "pending_instruction_id",
    )
    stable = {key: command.get(key) for key in keys}
    raw = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _finite_positive(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result > 0 else None


def _evidence_supported(evidence: Any, transcript: str) -> bool:
    if not isinstance(evidence, list) or not evidence:
        return False
    normalized = normalize_text(transcript)
    return any(
        isinstance(item, str)
        and len(normalize_text(item)) >= 4
        and normalize_text(item) in normalized
        for item in evidence[:8]
    )


def validate_presenter_command(
    candidate: dict[str, Any],
    *,
    transcript: str,
    session_id: str,
    source_segment_id: str,
    source_timestamp: str,
    market_type: str,
    expected_asset: str,
) -> dict[str, Any]:
    """Return a normalized command only when all presenter gates pass.

    `candidate` is model output and must never be trusted directly. The caller
    persists the returned object and executes only a VALIDATED ledger item.
    """
    if not isinstance(candidate, dict):
        return {"valid": False, "status": "REJECTED", "reason": "Extractor output is not an object."}
    market = str(market_type or "").strip().upper()
    expected = str(expected_asset or "").strip().upper()
    if market not in {"NSE_OPTIONS", "MT5"} or not expected:
        return {"valid": False, "status": "WAITING", "reason": "Market context is missing or unsupported."}
    command_type = str(candidate.get("command_type") or "UNKNOWN").strip().upper()
    if command_type not in COMMAND_TYPES:
        command_type = "UNKNOWN"
    try:
        confidence = max(0, min(100, int(candidate.get("command_confidence") or 0)))
    except (TypeError, ValueError):
        confidence = 0
    contradictions = candidate.get("contradictions") if isinstance(candidate.get("contradictions"), list) else []
    contradictions = [str(item)[:300] for item in contradictions[:12]]
    explicit = candidate.get("explicit") is True
    current = candidate.get("current") is True
    ambiguous = candidate.get("ambiguous") is True
    normalized = normalize_text(transcript)

    reason = ""
    if len(normalized) < 8:
        reason = "Transcript segment is too short to establish an instruction."
    elif not looks_like_presenter_command(transcript):
        reason = "No explicit trade-command language was detected."
    elif _HISTORICAL_OR_HYPOTHETICAL.search(transcript):
        reason = "Historical or hypothetical context is present; execution is refused."
    elif command_type == "ENTRY" and _NEGATED_ENTRY.search(transcript):
        reason = "The transcript negates the entry instruction."
    elif command_type in {"COMMENTARY", "HISTORICAL", "HYPOTHETICAL", "UNKNOWN"}:
        reason = f"Transcript was classified as {command_type}; it cannot authorize execution."
    elif not explicit or not current:
        reason = "The extractor did not establish an explicit current presenter instruction."
    elif ambiguous:
        reason = "The presenter instruction is ambiguous."
    elif contradictions:
        reason = "Conflicting evidence was reported by the extractor."
    elif confidence < 90:
        reason = "Presenter-command extraction confidence is below 90%."
    elif not _evidence_supported(candidate.get("evidence"), transcript):
        reason = "The extractor did not provide evidence traceable to this transcript segment."

    payload: dict[str, Any] = {
        "session_id": str(session_id),
        "source_segment_id": str(source_segment_id),
        "source_timestamp": str(source_timestamp),
        "transcript": str(transcript)[:4000],
        "market_type": market,
        "source_asset": expected,
        "command_type": command_type,
        "command_confidence": confidence,
        "explicit": explicit,
        "current": current,
        "ambiguous": ambiguous,
        "contradictions": contradictions,
        "evidence": [str(x)[:500] for x in candidate.get("evidence", [])[:8]] if isinstance(candidate.get("evidence"), list) else [],
        "model_version": str(candidate.get("model_version") or "unknown")[:100],
    }

    if not reason:
        if market == "NSE_OPTIONS":
            underlying = str(candidate.get("underlying") or "").strip().upper()
            if underlying not in {"NIFTY", "BANKNIFTY"} or expected != underlying:
                reason = "NSE source asset and presenter underlying do not match exactly."
            elif command_type == "ENTRY":
                option_type = str(candidate.get("option_type") or "").strip().upper()
                direction = str(candidate.get("direction") or "").strip().upper()
                strike = _finite_positive(candidate.get("strike"))
                entry = _finite_positive(candidate.get("entry_price"))
                stop = _finite_positive(candidate.get("stop_loss"))
                target = _finite_positive(candidate.get("target"))
                if direction != "BUY":
                    reason = "Only long BUY CE/PE option entries are supported; SELL-to-open is rejected."
                elif option_type not in {"CE", "PE"} or None in (strike, entry, stop, target):
                    reason = "NSE entry requires exact underlying, CE/PE, strike, entry, stop-loss and target."
                elif not stop < entry < target:
                    reason = "NSE long-option prices must satisfy stop-loss < entry < target."
                else:
                    payload.update(underlying=underlying, direction=direction, option_type=option_type,
                                   strike=strike, entry_price=entry, stop_loss=stop, target=target)
            else:
                payload["underlying"] = underlying
                payload["target_trade_id"] = str(candidate.get("target_trade_id") or "").strip()[:80] or None
                if command_type == "MODIFY_SL":
                    stop = _finite_positive(candidate.get("stop_loss"))
                    if not payload["target_trade_id"] or stop is None:
                        reason = "MODIFY_SL requires an exact open trade ID and positive new stop-loss."
                    else:
                        payload["stop_loss"] = stop
                elif command_type == "MODIFY_TARGET":
                    target = _finite_positive(candidate.get("target"))
                    if not payload["target_trade_id"] or target is None:
                        reason = "MODIFY_TARGET requires an exact open trade ID and positive new target."
                    else:
                        payload["target"] = target
                elif command_type == "PARTIAL_EXIT":
                    quantity = candidate.get("quantity")
                    try:
                        quantity = int(quantity)
                    except (TypeError, ValueError):
                        quantity = 0
                    if not payload["target_trade_id"] or quantity <= 0:
                        reason = "PARTIAL_EXIT requires an exact open trade ID and positive quantity."
                    else:
                        payload["quantity"] = quantity
                elif command_type == "FULL_EXIT":
                    if not payload["target_trade_id"]:
                        reason = "FULL_EXIT requires an exact open trade ID."
                elif command_type == "CANCEL":
                    pending = str(candidate.get("pending_instruction_id") or "").strip()[:80]
                    if not pending:
                        reason = "CANCEL requires the exact pending instruction ID."
                    else:
                        payload["pending_instruction_id"] = pending
                else:
                    reason = f"Unsupported NSE presenter command: {command_type}."
        else:  # IC Markets MT5
            symbol = str(candidate.get("symbol") or "").strip().upper()
            if symbol != expected:
                reason = "Presenter symbol does not match the exact selected MT5 symbol."
            elif command_type == "ENTRY":
                direction = str(candidate.get("direction") or "").strip().upper()
                entry = _finite_positive(candidate.get("entry_price"))
                stop = _finite_positive(candidate.get("stop_loss"))
                target = _finite_positive(candidate.get("target"))
                geometry = (stop < entry < target) if direction == "BUY" else (target < entry < stop) if direction == "SELL" else False
                if direction not in {"BUY", "SELL"} or None in (entry, stop, target) or not geometry:
                    reason = "MT5 entry requires exact symbol, BUY/SELL, entry, stop and target with valid geometry."
                else:
                    payload.update(symbol=symbol, direction=direction, entry_price=entry, stop_loss=stop, target=target)
            else:
                payload["target_trade_id"] = str(candidate.get("target_trade_id") or "").strip()[:80] or None
                if not payload["target_trade_id"]:
                    reason = "MT5 lifecycle action requires an exact open position ticket from this stream."
                elif command_type == "MODIFY_SL":
                    stop = _finite_positive(candidate.get("stop_loss"))
                    if stop is None:
                        reason = "MT5 MODIFY_SL requires a positive new stop-loss."
                    else:
                        payload["stop_loss"] = stop
                elif command_type == "MODIFY_TARGET":
                    target = _finite_positive(candidate.get("target"))
                    if target is None:
                        reason = "MT5 MODIFY_TARGET requires a positive new target."
                    else:
                        payload["target"] = target
                elif command_type == "PARTIAL_EXIT":
                    try:
                        quantity = float(candidate.get("quantity"))
                    except (TypeError, ValueError):
                        quantity = 0.0
                    if not math.isfinite(quantity) or quantity <= 0:
                        reason = "MT5 PARTIAL_EXIT requires a positive broker volume."
                    else:
                        payload["quantity"] = quantity
                elif command_type == "FULL_EXIT":
                    pass
                elif command_type == "CANCEL":
                    reason = "MT5 CANCEL of an entry is not supported after terminal claim; use FULL_EXIT for an open position."
                else:
                    reason = f"Unsupported MT5 presenter command: {command_type}."

    sync = candidate.get("audio_video_sync") if isinstance(candidate.get("audio_video_sync"), dict) else {}
    payload["audio_video_sync"] = {
        "audio_segment_id": str(sync.get("audio_segment_id") or source_segment_id)[:120],
        "visual_review_age_seconds": sync.get("visual_review_age_seconds") if isinstance(sync.get("visual_review_age_seconds"), (int, float)) else None,
        "visual_confirmed": sync.get("visual_confirmed") is True,
        "entry_visual_confirmed": sync.get("entry_visual_confirmed") is True,
        "matched_visual_fields": [str(x)[:40] for x in sync.get("matched_visual_fields", [])[:12]] if isinstance(sync.get("matched_visual_fields"), list) else [],
        "result": str(sync.get("result") or "WAIT")[:20],
        "contradictions": [str(x)[:240] for x in sync.get("contradictions", [])[:12]] if isinstance(sync.get("contradictions"), list) else [],
    }
    payload["fingerprint"] = command_fingerprint(payload)
    payload["valid"] = not bool(reason)
    payload["status"] = "VALIDATED" if not reason else "WAITING"
    payload["reason"] = reason or "Explicit current presenter command passed structural validation."
    return payload


async def extract_presenter_command(
    *, transcript: str, market_type: str, expected_asset: str,
    session_id: str, source_segment_id: str, received_at_unix_ms: int,
    api_key: str, model: str,
) -> dict[str, Any]:
    """Ask Gemini for structured extraction; returns raw untrusted candidate data."""
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured; presenter extraction is unavailable.")
    schema = {
        "command_type": "ENTRY|MODIFY_SL|MODIFY_TARGET|PARTIAL_EXIT|FULL_EXIT|CANCEL|COMMENTARY|HISTORICAL|HYPOTHETICAL|UNKNOWN",
        "command_confidence": 0,
        "explicit": False,
        "current": False,
        "ambiguous": True,
        "contradictions": [],
        "underlying": None,
        "symbol": None,
        "direction": None,
        "option_type": None,
        "strike": None,
        "entry_price": None,
        "stop_loss": None,
        "target": None,
        "target_trade_id": None,
        "quantity": None,
        "pending_instruction_id": None,
        "evidence": [],
        "model_version": model,
    }
    system = (
        "You are a literal presenter-command extractor for a trading assistant. You do not recommend trades. "
        "Return exactly one JSON object matching this schema: " + json.dumps(schema) + "\n"
        "Extract only what the presenter explicitly says in the CURRENT utterance. Do not fill missing values, "
        "do not infer from charts or old spreadsheet rows, and do not correct speech recognition. Support Hindi, "
        "English and Hinglish. Distinguish historical recaps, hypothetical examples and education from live commands. "
        "Set explicit=true and current=true only when the presenter is clearly instructing an action now. "
        "Otherwise command_type must be COMMENTARY, HISTORICAL, HYPOTHETICAL or UNKNOWN, with flags false. "
        "For NSE_OPTIONS only BUY CE/PE ENTRY is supported; a SELL entry is unsupported. For MT5 use the exact "
        "selected symbol. Lifecycle commands require the exact trade/instruction ID and any required quantity/price. "
        "Evidence must be one or more verbatim short substrings of the supplied transcript. Do not use video, "
        "spreadsheet context, market predictions or prior transcript context as authorization."
    )
    user = {
        "market_type": market_type,
        "expected_asset": expected_asset,
        "session_id": session_id,
        "source_segment_id": source_segment_id,
        "received_at_unix_ms": int(received_at_unix_ms),
        "transcript": transcript,
    }
    async with httpx.AsyncClient(timeout=35) as client:
        response = await client.post(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            headers={"x-goog-api-key": api_key, "Api-Revision": "2026-05-20"},
            json={"model": model, "input": [{"type": "text", "text": system + "\n\nINPUT:\n" + json.dumps(user, ensure_ascii=False)}], "store": False},
        )
        response.raise_for_status()
        payload = response.json()
    raw = payload.get("output_text")
    if not raw:
        parts: list[str] = []
        for step in payload.get("steps", []):
            if step.get("type") == "model_output":
                parts.extend(part.get("text", "") for part in step.get("content", []) if part.get("type") == "text")
        raw = "\n".join(parts)
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(raw or "").strip(), flags=re.IGNORECASE)
    result = json.loads(cleaned)
    if not isinstance(result, dict):
        raise ValueError("Presenter extractor returned a non-object JSON response.")
    result.setdefault("model_version", model)
    return result
