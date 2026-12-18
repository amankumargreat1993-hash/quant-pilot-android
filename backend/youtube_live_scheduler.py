"""Server-owned, 15-minute YouTube live discovery and resource-adaptive multi-feed supervisor.

The scheduler runs inside the QUANT PILOT backend, not the browser. It scans the
four fixed queries plus an optional custom query, saves newly found channels,
keeps a dashboard catalogue of results, and auto-fills the hardware-adaptive concurrent analysis slots.
A managed worker ingests the exact selected video URL and is stopped only after yt-dlp confirms that video is no longer live;
transient network errors are treated as UNKNOWN and do not kill the feed.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from youtube_channels import search_live_streams

LOG = logging.getLogger("quant_pilot.youtube_discovery")
ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / ".youtube_live_discovery.json"
POLL_SECONDS = 900
PRESET_QUERIES = (
    ("NIFTY BANKNIFTY OPTION BUYING LIVE", "NSE_OPTIONS"),
    ("NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE", "NSE_OPTIONS"),
    ("GOLD BTCUSD TRADING LIVE", "MT5"),
    ("FOREX GOLD BTCUSD TRADING LIVE", "MT5"),
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def _read_state() -> dict[str, Any]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(STATE_FILE)


def get_discovery_state() -> dict[str, Any]:
    state = _read_state()
    state.setdefault("enabled", True)
    state.setdefault("poll_seconds", POLL_SECONDS)
    state.setdefault("queries", [q for q, _ in PRESET_QUERIES])
    state.setdefault("latest_results", [])
    state.setdefault("last_scan_at", None)
    state.setdefault("next_scan_at", None)
    state.setdefault("active_auto_stream", None)
    state.setdefault("active_auto_streams", [])
    state.setdefault("suppressed_video_ids", [])
    state.setdefault("last_scan_errors", [])
    state.setdefault("custom_query", "")
    try:
        import multi_stream_manager as manager
        state["resource_profile"] = manager._resource_snapshot()
        state["active_limit"] = manager._active_limit(state["resource_profile"])
        state["active_count"] = manager._active_count()
    except Exception:
        state.setdefault("active_limit", 1)
        state.setdefault("active_count", 0)
    return state


def set_custom_query(query: str) -> dict[str, Any]:
    clean = " ".join(str(query or "").split())
    if clean and (len(clean) < 3 or len(clean) > 160):
        raise ValueError("Custom YouTube query must contain 3–160 characters.")
    state = get_discovery_state()
    state["custom_query"] = clean
    _write_state(state)
    return {"custom_query": clean, "saved": True}


def _query_list(state: dict[str, Any]) -> list[tuple[str, str]]:
    queries = list(PRESET_QUERIES)
    custom = " ".join(str(state.get("custom_query") or "").split())
    if custom and custom.casefold() not in {q.casefold() for q, _ in queries}:
        upper = custom.upper()
        mt5 = any(term in upper for term in ("GOLD", "XAU", "BTC", "BITCOIN", "FOREX", "EURUSD", "GBPUSD", "USDJPY"))
        queries.append((custom, "MT5" if mt5 else "NSE_OPTIONS"))
    return queries


def _classify(result: dict[str, Any], query: str, market_type: str) -> dict[str, Any] | None:
    """Classify only from explicit symbols in the LIVE result title.

    Search terms contain several instruments by design; they must never be
    allowed to decide the instrument of a particular broadcast.
    """
    title = str(result.get("title") or "").upper()
    enriched = dict(result)
    if market_type == "NSE_OPTIONS":
        bank = "BANKNIFTY" in title or "BANK NIFTY" in title
        nifty = bool(__import__("re").search(r"(?<!BANK)\bNIFTY\b", title)) or "NIFTY 50" in title
        sensex = "SENSEX" in title
        if bank and nifty:
            return None  # ambiguous instrument title; never guess the underlying
        if bank:
            underlying = "BANKNIFTY"
        elif nifty:
            underlying = "NIFTY"
        elif sensex:
            enriched.update({"market_type": "UNSUPPORTED", "underlying": None,
                             "unsupported_reason": "SENSEX is not supported by this NIFTY/BANKNIFTY release."})
            enriched["search_query"] = query
            return enriched
        else:
            return None
        enriched.update({"market_type": "NSE_OPTIONS", "underlying": underlying, "mt5_symbol": "XAUUSD"})
    else:
        btc = any(term in title for term in ("BTCUSD", "BTC USD", "BITCOIN"))
        gold = any(term in title for term in ("XAUUSD", "XAU USD", "GOLD"))
        if btc and gold:
            return None  # dual-asset title: keep it visible only after a dedicated classification model exists
        if btc:
            symbol = "BTCUSD"
        elif gold:
            symbol = "XAUUSD"
        else:
            return None
        enriched.update({"market_type": "MT5", "underlying": "NIFTY", "mt5_symbol": symbol})
    enriched["search_query"] = query
    return enriched


def _stable_channel_id(manager: Any, result: dict[str, Any]) -> str:
    channel_url = str(result.get("channel_url") or "").rstrip("/")
    for existing in manager._all_channels():
        if str(existing.get("url") or "").rstrip("/") == channel_url:
            return str(existing["id"])
    name = str(result.get("channel_name") or "YouTube channel").strip()[:100]
    base = manager.slugify_channel(name)[:32]
    digest = hashlib.sha256(channel_url.encode("utf-8")).hexdigest()[:6]
    candidate = base
    used = {str(item.get("id")) for item in manager._all_channels()}
    if candidate in used:
        candidate = f"{base[:32]}-{digest}"
    suffix = 1
    while candidate in used:
        candidate = f"{base[:28]}-{digest}-{suffix}"
        suffix += 1
    return candidate[:40]


def _save_discovered_channel(manager: Any, result: dict[str, Any]) -> str | None:
    channels = manager._all_channels()
    channel_url = str(result.get("channel_url") or "").strip()
    if not channel_url:
        return None
    for existing in channels:
        if str(existing.get("url") or "").rstrip("/") == channel_url.rstrip("/"):
            market_type = str(result.get("market_type") or "")
            categories = list(dict.fromkeys([*(existing.get("categories") or []), market_type]))
            if market_type in {"NSE_OPTIONS", "MT5"} and categories != (existing.get("categories") or []):
                merged = dict(existing)
                merged["categories"] = categories
                manager._save_override(merged)
            return str(existing["id"])
    if len(channels) >= manager.MAX_CHANNELS:
        return None
    channel_id = _stable_channel_id(manager, result)
    market_type = str(result["market_type"])
    channel = manager._normalise_channel({
        "id": channel_id,
        "name": str(result.get("channel_name") or result.get("title") or "YouTube live channel")[:100],
        "categories": [market_type],
        "url": channel_url,
        "default_underlying": str(result.get("underlying") or "NIFTY"),
        "default_mt5_symbol": str(result.get("mt5_symbol") or "XAUUSD"),
        "source_note": f"Auto-discovered every 15 minutes: {str(result.get('search_query') or '')[:120]}",
    })
    manager._save_override(channel)
    return channel_id


class _JSONRequest:
    """Minimal adapter so the scheduler can reuse the exact validated start route."""
    def __init__(self, payload: dict[str, Any]):
        self.payload = payload

    async def json(self) -> dict[str, Any]:
        return dict(self.payload)


async def _check_live(url: str) -> bool:
    """Full metadata verification for one exact public YouTube video or channel live URL."""
    import sys
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "yt_dlp", "--no-warnings", "--skip-download", "--dump-single-json", url,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=50)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("Live-state verification timed out; status remains UNKNOWN.")
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", "replace")[-400:].strip()
        raise RuntimeError("Live-state verification failed; status remains UNKNOWN. " + detail)
    try:
        payload = json.loads(stdout.decode("utf-8", "replace"))
    except Exception as exc:
        raise RuntimeError("Live-state verification returned invalid metadata; status remains UNKNOWN.") from exc
    entries = payload.get("entries") if isinstance(payload, dict) else None
    candidates = entries if isinstance(entries, list) else [payload]
    saw_definitive_state = False
    for entry in candidates:
        if not isinstance(entry, dict):
            continue
        live_status = str(entry.get("live_status") or "").casefold()
        availability = str(entry.get("availability") or "").casefold()
        is_live = entry.get("is_live") is True or live_status == "is_live"
        if is_live:
            if availability == "public":
                return True
            if availability in {"private", "premium_only", "subscriber_only", "needs_auth", "unlisted"}:
                saw_definitive_state = True
                continue
            # yt-dlp returned metadata but did not prove public availability.
            # This is not evidence that a known feed ended: keep it UNKNOWN.
            raise RuntimeError("Live-state metadata did not confirm public availability; status remains UNKNOWN.")
        if live_status in {"was_live", "not_live", "is_upcoming", "post_live", "post-live"}:
            saw_definitive_state = True
            continue
        if entry.get("is_live") is False and availability in {"public", "private", "premium_only", "subscriber_only", "needs_auth", "unlisted"}:
            saw_definitive_state = True
            continue
    if saw_definitive_state:
        return False
    raise RuntimeError("Live-state metadata did not contain a definitive live/ended state; status remains UNKNOWN.")


async def _retire_ended_auto_feed(manager: Any, state: dict[str, Any]) -> bool:
    """Reconcile every scheduler-owned feed; UNKNOWN never terminates a worker."""
    from fastapi import HTTPException
    active_records: list[dict[str, Any]] = []
    with manager._LOCK:
        managed = [(session_id, item) for session_id, item in list(manager._SESSIONS.items())
                   if item.get("auto_discovery")]
    for session_id, item in managed:
        live_url = str(item.get("auto_discovery_video_url") or item.get("url") or "").strip()
        if not item.get("auto_discovery_video_url"):
            live_url = str(item.get("auto_discovery_channel_url") or live_url).rstrip("/")
            if live_url and not live_url.endswith("/live"):
                live_url += "/live"
        try:
            still_live = await _check_live(live_url)
        except Exception as exc:
            active_records.append({
                "stream_id": session_id, "channel_name": item.get("channel_name"),
                "status": "LIVE_STATE_UNKNOWN",
                "verification_error": f"{type(exc).__name__}: {str(exc)[:180]}",
                "last_checked_at": _iso(),
            })
            # A temporary YouTube or network failure is not proof a feed ended.
            continue
        if still_live:
            item["last_live_verified_at"] = time.time()
            session_status = manager._session_status(item)
            ended_status = str(session_status.get("status") or "").upper()
            if ended_status == "STOPPED":
                suppressed = state.setdefault("suppressed_video_ids", [])
                video_id = str(item.get("auto_discovery_video_id") or "")
                if video_id and video_id not in suppressed:
                    suppressed.append(video_id)
                state["suppressed_video_ids"] = suppressed[-100:]
                item["auto_discovery"] = False
                continue
            if ended_status in {"ERROR", "ENDED"}:
                item["auto_discovery"] = False
                continue
            active_records.append({
                "stream_id": session_id, "channel_name": item.get("channel_name"),
                "video_id": item.get("auto_discovery_video_id"),
                "status": session_status.get("status", "LIVE"), "last_checked_at": _iso(),
            })
            continue
        try:
            with manager._LOCK:
                manager._stop_instance(session_id)
        except HTTPException:
            pass
        item["auto_discovery"] = False
        item["status"] = "ENDED"
        item["ended_at"] = _iso()
        state.setdefault("ended_streams", [])
        state["ended_streams"] = ([{
            "stream_id": session_id, "channel_name": item.get("channel_name"),
            "ended_at": _iso(),
            "reason": "YouTube metadata confirmed that the current public livestream has ended or is no longer available.",
        }] + state["ended_streams"])[:30]
        LOG.info("Auto-discovery stopped ended YouTube livestream %s (%s).", item.get("channel_name"), session_id)
    state["active_auto_streams"] = active_records
    state["active_auto_stream"] = active_records[0] if active_records else None
    return bool(active_records)


async def _start_first_auto_candidate(manager: Any, state: dict[str, Any]) -> bool:
    """Fill every available auto-follow slot, never exceeding adaptive capacity."""
    started_any = False
    candidates = state.get("latest_results") if isinstance(state.get("latest_results"), list) else []
    suppressed = {str(value) for value in state.get("suppressed_video_ids", [])}
    capacity_fn = getattr(manager, "_active_limit", None)
    capacity = int(capacity_fn()) if callable(capacity_fn) else 1
    for candidate in candidates[:40]:
        if manager._active_count() >= capacity:
            break
        market_type = str(candidate.get("market_type") or "")
        market_counter = getattr(manager, "_active_count", None)
        if callable(market_counter) and market_type in {"NSE_OPTIONS", "MT5"}:
            try:
                market_active = int(market_counter(market_type))
            except TypeError:  # compatibility for isolated test doubles/older manager shims
                market_active = 0
            if market_active >= int(getattr(manager, "MAX_ACTIVE_PER_MARKET", 5)):
                continue
        video_id = str(candidate.get("video_id") or candidate.get("video_url") or "")
        if video_id and video_id in suppressed:
            continue
        channel_id = candidate.get("channel_id")
        market_type = str(candidate.get("market_type") or "")
        if not channel_id or market_type not in {"NSE_OPTIONS", "MT5"}:
            continue
        try:
            if callable(getattr(manager, "instance_id_for", None)):
                instance_id = manager.instance_id_for(str(channel_id), market_type)
            else:
                instance_id = f"{channel_id}-{'mt5' if market_type == 'MT5' else 'nse_options'}"
        except Exception:
            continue
        with manager._LOCK:
            existing = manager._SESSIONS.get(instance_id)
            alive_check = getattr(manager, "_instance_is_alive", None)
            existing_alive = bool(alive_check(existing)) if existing and callable(alive_check) else bool(existing and existing.get("status") not in {"STOPPED", "ERROR", "ENDED"})
            if existing and existing_alive:
                continue
            duplicate_video = any(
                str(item.get("auto_discovery_video_id") or "") == video_id
                and (bool(alive_check(item)) if callable(alive_check) else item.get("status") not in {"STOPPED", "ERROR", "ENDED"})
                for item in manager._SESSIONS.values()
            )
        if duplicate_video:
            continue
        try:
            if not await _check_live(str(candidate.get("video_url") or "")):
                continue
        except Exception as exc:
            LOG.info("Auto-start skipped because live state is unknown for %s (%s).",
                     candidate.get("channel_name"), type(exc).__name__)
            continue
        payload = {
            "channel_id": channel_id, "market_type": market_type,
            "url": candidate["video_url"], "auto_discovery": True,
            "auto_discovery_video_id": candidate.get("video_id"),
            "auto_discovery_video_url": candidate.get("video_url"),
            "auto_discovery_channel_url": candidate.get("channel_url"),
            "underlying": candidate.get("underlying") or "NIFTY",
            "mt5_symbol": candidate.get("mt5_symbol") or "XAUUSD",
        }
        try:
            started_result = await manager.start_stream(_JSONRequest(payload))
            stream = started_result.get("stream") or {}
            stream_id = str(stream.get("stream_id") or instance_id)
            if started_result.get("already_running"):
                continue  # A manually started stream is not taken over by discovery.
            with manager._LOCK:
                live_item = manager._SESSIONS.get(stream_id)
                if live_item is not None:
                    live_item["auto_discovery"] = True
                    live_item["auto_discovery_query"] = candidate.get("search_query")
                    live_item["auto_discovery_video_id"] = candidate.get("video_id")
                    live_item["auto_discovery_video_url"] = candidate.get("video_url")
                    live_item["auto_discovery_channel_url"] = candidate.get("channel_url")
                    live_item["auto_discovery_started_at"] = time.time()
            active_records = state.setdefault("active_auto_streams", [])
            active_records = [record for record in active_records if record.get("stream_id") != stream_id]
            active_records.append({
                "stream_id": stream_id, "channel_name": candidate.get("channel_name"),
                "video_title": candidate.get("title"), "video_id": candidate.get("video_id"),
                "market_type": market_type, "underlying": candidate.get("underlying"),
                "mt5_symbol": candidate.get("mt5_symbol"), "query": candidate.get("search_query"),
                "status": stream.get("status", "STARTING"), "started_at": _iso(),
            })
            state["active_auto_streams"] = active_records
            state["active_auto_stream"] = active_records[0] if active_records else None
            started_any = True
            LOG.info("Auto-follow started exact verified video %s from channel %s (%s).",
                     candidate.get("video_id"), candidate.get("channel_name"), market_type)
        except Exception as exc:
            state.setdefault("auto_start_errors", [])
            state["auto_start_errors"] = ([{
                "channel": candidate.get("channel_name"),
                "error": f"{type(exc).__name__}: {str(exc)[:220]}", "at": _iso(),
            }] + state["auto_start_errors"])[:20]
            LOG.warning("Could not auto-start discovered channel %s (%s).",
                        candidate.get("channel_name"), type(exc).__name__)
    return started_any


async def monitor_once() -> dict[str, Any]:
    """Check the auto-followed feed each minute, independent of the search cadence."""
    import multi_stream_manager as manager
    state = get_discovery_state()
    await _retire_ended_auto_feed(manager, state)
    if manager._active_count() < manager._active_limit():
        await _start_first_auto_candidate(manager, state)
    _write_state(state)
    return state


async def scan_once() -> dict[str, Any]:
    """Run one complete discovery pass; exposed for deterministic integration tests."""
    import multi_stream_manager as manager

    state = get_discovery_state()
    started = _now()
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen: set[str] = set()
    queries = _query_list(state)
    search_slots = asyncio.Semaphore(2)

    async def run_query(query: str, market_type: str):
        async with search_slots:
            try:
                found = await search_live_streams(query, max_results=10)
                return query, market_type, found, None
            except Exception as exc:
                return query, market_type, [], f"{type(exc).__name__}: {str(exc)[:320]}"

    query_results = await asyncio.gather(*(run_query(query, market) for query, market in queries))
    for query, market_type, found, error in query_results:
        if error:
            errors.append({"query": query, "error": error})
            LOG.warning("YouTube discovery query failed (%s): %s", query, error)
            continue
        for raw in found:
            classified = _classify(raw, query, market_type)
            if not classified:
                continue
            video_id = str(classified.get("video_id") or classified.get("video_url") or "")
            if not video_id or video_id in seen:
                continue
            seen.add(video_id)
            if classified.get("market_type") in {"NSE_OPTIONS", "MT5"}:
                channel_id = _save_discovered_channel(manager, classified)
            else:
                channel_id = None  # Unsupported SENSEX-only results remain visible but cannot be auto-followed.
            classified["channel_id"] = channel_id
            classified["catalogued"] = channel_id is not None
            results.append(classified)

    # Merge query lists by current live viewers first, with popularity score and
    # original order as stable tie-breakers. This avoids preset-order bias.
    results.sort(key=lambda item: (
        int(item.get("live_viewers") or 0), int(item.get("popularity_score") or 0),
        str(item.get("title") or "").casefold()), reverse=True)
    state["latest_results"] = results[:40]
    state["last_scan_started_at"] = _iso(started)
    state["last_scan_at"] = _iso()
    state["next_scan_at"] = _iso(_now() + timedelta(seconds=POLL_SECONDS))
    state["last_scan_errors"] = errors
    state["last_scan_status"] = "OK" if not errors else ("PARTIAL" if results else "ERROR")
    state["query_results_count"] = len(results)
    state["resource_profile"] = manager._resource_snapshot()
    state["active_limit"] = manager._active_limit(state["resource_profile"])
    state["active_count"] = manager._active_count()

    await _retire_ended_auto_feed(manager, state)
    if manager._active_count() < manager._active_limit():
        await _start_first_auto_candidate(manager, state)

    # Avoid overwriting a custom query changed while a search was in progress.
    latest = get_discovery_state()
    if latest.get("custom_query") != state.get("custom_query"):
        state["custom_query"] = latest.get("custom_query", "")
    _write_state(state)
    return state


async def discovery_scheduler_loop() -> None:
    """Search every 15 minutes and monitor the selected broadcast every minute."""
    LOG.info("YouTube discovery active: four preset queries + optional custom query every 15 minutes; live results prefer 500+ concurrent viewers, then top-five popularity fallback; max 10 feeds (5 NSE + 5 MT5) subject to adaptive host headroom; feed state checked every 60 seconds.")
    last_scan = 0.0
    while True:
        started = time.monotonic()
        try:
            if not last_scan or started - last_scan >= POLL_SECONDS:
                await scan_once()
                last_scan = time.monotonic()
            else:
                await monitor_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("YouTube discovery/supervisor cycle failed; the next cycle will retry.")
        elapsed = time.monotonic() - started
        await asyncio.sleep(max(5.0, 60.0 - elapsed))
