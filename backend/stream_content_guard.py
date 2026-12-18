"""Fail-closed content-state gate for livestream-driven trade decisions.

This module does not attempt to manipulate the YouTube player or skip ads.
It prevents advertisements, interstitials and uncertain frames from authorizing
new entries or presenter-driven lifecycle actions.
"""
from __future__ import annotations

from typing import Any

CONTENT_STATES = frozenset({
    "LIVE_MARKET_CONTENT",
    "ADVERTISEMENT",
    "NON_MARKET_CONTENT",
    "UNKNOWN",
})


def normalize_content_state(value: Any) -> str:
    candidate = str(value or "UNKNOWN").strip().upper()
    return candidate if candidate in CONTENT_STATES else "UNKNOWN"


def market_content_confirmed(value: Any) -> bool:
    return normalize_content_state(value) == "LIVE_MARKET_CONTENT"


def gate_decision(decision: Any, content_state: Any) -> str:
    """Only fresh model-confirmed market content can retain a trade signal."""
    candidate = str(decision or "WAIT").strip().upper()
    if candidate not in {"NO_TRADE", "WAIT", "REVIEW_SIGNAL"}:
        candidate = "WAIT"
    return candidate if market_content_confirmed(content_state) else "WAIT"
