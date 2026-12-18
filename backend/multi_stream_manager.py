"""Bounded multi-livestream manager with isolated per-channel state.

Supports 50 saved YouTube channels and one active worker session maximum on the low-resource Windows profile.
The default and maximum active limit are both 1; this cap protects CPU and RAM.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from youtube_channels import search_live_streams

ROOT = Path(__file__).resolve().parent
STATIC_CATALOG = ROOT / "static" / "stream-catalog.json"
RUNTIME_CATALOG = ROOT / ".multi_stream_channels.json"
RUNTIME_SETTINGS = ROOT / ".multi_stream_settings.json"
TOKEN_FILE = ROOT / ".multi_stream_secret"
MAX_CHANNELS = 50
MAX_ACTIVE_STREAMS = 1
ALLOWED_CATEGORIES = {"NSE_OPTIONS", "MT5"}
YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",
}
CHANNEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,80}$")
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._/-]{1,24}$")
router = APIRouter(prefix="/api/multi-streams", tags=["multi-streams"])
_LOCK = threading.RLock()
_SESSIONS: dict[str, dict[str, Any]] = {}
_PROCESSES: dict[str, subprocess.Popen[Any]] = {}


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback


def _write_json(path: Path, value: Any) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _load_token() -> str:
    configured = os.getenv("QP_STREAM_INTERNAL_TOKEN", "").strip()
    if configured:
        return configured
    try:
        value = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(value) >= 32:
            return value
    except OSError:
        pass
    value = secrets.token_urlsafe(40)
    try:
        TOKEN_FILE.write_text(value, encoding="utf-8")
        try:
            TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    except OSError as exc:
        raise RuntimeError("Cannot create backend/.multi_stream_secret; check backend directory permissions.") from exc
    return value


STREAM_INTERNAL_TOKEN = _load_token()


def is_youtube_url(value: str) -> bool:
    try:
        parsed = urlparse(str(value).strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme in {"http", "https"} and host in YOUTUBE_HOSTS and bool(parsed.path) and parsed.path != "/results"
    except Exception:
        return False


def validate_youtube_url(value: str) -> str:
    clean = str(value or "").strip().strip("'\"")
    if len(clean) > 500 or not clean:
        raise ValueError("Enter a YouTube channel URL, @handle, channel name or livestream URL.")
    if re.match(r"(?i)^(?:www[.])?youtube[.]com/", clean):
        clean = "https://" + clean
    if is_youtube_url(clean):
        return clean
    if re.fullmatch(r"@[A-Za-z0-9._-]{3,30}", clean):
        return clean
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", clean):
        return clean
    if not re.match(r"(?i)^https?://", clean) and "/" not in clean and "\\" not in clean:
        if re.fullmatch(r"[A-Za-z0-9_ .,'()&+!-]{2,100}", clean, flags=re.UNICODE):
            return clean
    raise ValueError("Enter a YouTube channel URL, @handle, exact channel name or public livestream URL.")


def normalise_categories(value: Any) -> list[str]:
    if isinstance(value, str):
        values = ["NSE_OPTIONS", "MT5"] if value.strip().upper() == "BOTH" else [value.strip().upper()]
    elif isinstance(value, list):
        values = [str(item).strip().upper() for item in value]
    else:
        raise ValueError("Choose NSE_OPTIONS, MT5, or BOTH.")
    values = list(dict.fromkeys(values))
    if not values or any(item not in ALLOWED_CATEGORIES for item in values):
        raise ValueError("Categories must contain NSE_OPTIONS and/or MT5.")
    return values


def slugify_channel(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:40]
    return slug or "youtube-channel"


def instance_id_for(channel_id: str, market_type: str) -> str:
    market = str(market_type).strip().upper()
    if not CHANNEL_ID_RE.fullmatch(str(channel_id)) or market not in ALLOWED_CATEGORIES:
        raise ValueError("Invalid channel ID or market category.")
    value = f"{channel_id}-{'mt5' if market == 'MT5' else 'nse_options'}"
    if not SESSION_ID_RE.fullmatch(value):
        raise ValueError("Generated stream session ID is invalid.")
    return value


def _all_channels() -> list[dict[str, Any]]:
    base = _read_json(STATIC_CATALOG, [])
    merged: dict[str, dict[str, Any]] = {}
    if isinstance(base, list):
        for item in base:
            if isinstance(item, dict) and CHANNEL_ID_RE.fullmatch(str(item.get("id") or "")):
                merged[str(item["id"])] = dict(item)
    overrides = _read_json(RUNTIME_CATALOG, {})
    if isinstance(overrides, dict):
        for channel_id, item in overrides.items():
            if not CHANNEL_ID_RE.fullmatch(str(channel_id)) or not isinstance(item, dict):
                continue
            if item.get("deleted"):
                merged.pop(channel_id, None)
            else:
                merged[channel_id] = {**merged.get(channel_id, {}), **item}
    return sorted(merged.values(), key=lambda item: (str(item.get("name") or "").lower(), str(item.get("id") or "")))


def _save_override(channel: dict[str, Any]) -> None:
    current = _read_json(RUNTIME_CATALOG, {})
    if not isinstance(current, dict):
        current = {}
    current[channel["id"]] = channel
    _write_json(RUNTIME_CATALOG, current)


def _channel_by_id(channel_id: str) -> dict[str, Any] | None:
    return next((item for item in _all_channels() if item.get("id") == channel_id), None)


def mt5_review_for_session(instance_id: str) -> dict[str, Any] | None:
    """Return the latest fresh server-stored MT5 review, never client-supplied data."""
    with _LOCK:
        item = _SESSIONS.get(instance_id)
        if not item or item.get("market_type") != "MT5":
            return None
        review = item.get("last_review")
        review_at = float(item.get("last_review_at") or 0)
        if not isinstance(review, dict) or not review_at or time.time() - review_at > 60:
            return None
        return {
            "channel_name": str(item.get("channel_name") or "MT5 livestream")[:100],
            "review": dict(review),
        }


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 1:
        return False
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-Process -Id " + str(int(pid)) + " -ErrorAction Stop | Out-Null"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False,
            )
            return result.returncode == 0
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _is_ingest_pid(pid: int) -> bool:
    # Confirm a PID belongs to our stream worker before terminating it.
    if os.name == "nt":
        try:
            command = (
                '$p = Get-CimInstance Win32_Process -Filter "ProcessId = ' + str(int(pid)) + '"; '
                'if ($p) { $p.CommandLine }'
            )
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True, text=True, timeout=4, check=False,
            )
            return "stream_ingest.py" in (result.stdout or "")
        except Exception:
            return False
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        return "stream_ingest.py" in raw
    except OSError:
        return False


def _active_limit() -> int:
    saved = _read_json(RUNTIME_SETTINGS, {})
    try:
        value = int(saved.get("active_limit", os.getenv("QP_MAX_ACTIVE_STREAMS", "4"))) if isinstance(saved, dict) else int(os.getenv("QP_MAX_ACTIVE_STREAMS", "4"))
    except (TypeError, ValueError):
        value = 4
    return max(1, min(MAX_ACTIVE_STREAMS, value))


def _active_count() -> int:
    count = 0
    now = time.time()
    for item in _SESSIONS.values():
        proc = item.get("process")
        if proc is not None and proc.poll() is None:
            count += 1
        elif item.get("pid") and _pid_alive(int(item["pid"])) and now - float(item.get("heartbeat_at") or 0) <= 20:
            count += 1
    return count


def _session_status(item: dict[str, Any]) -> dict[str, Any]:
    proc = item.get("process")
    if proc is not None:
        code = proc.poll()
        if code is not None and item.get("status") not in {"STOPPED", "ERROR"}:
            item["status"] = "ERROR" if code else "STOPPED"
            item["exit_code"] = code
            item["ai_connected"] = False
    now = time.time()
    heartbeat_at = float(item.get("heartbeat_at") or 0)
    frame_at = float(item.get("frame_at") or 0)
    heartbeat_age = round(max(0.0, now - heartbeat_at), 1) if heartbeat_at else None
    frame_age = round(max(0.0, now - frame_at), 1) if frame_at else None
    pid = item.get("pid")
    if proc is None and pid and not _pid_alive(int(pid)) and item.get("status") not in {"STOPPED", "ERROR"} and heartbeat_age is not None and heartbeat_age > 20:
        item["status"] = "ERROR"
        item["last_error"] = "Worker process is no longer running."
    elif item.get("status") == "LIVE" and heartbeat_age is not None and heartbeat_age > 15:
        item["status"] = "RECONNECTING"
    result = {key: value for key, value in item.items() if key not in {"process", "frame", "frame_at", "heartbeat_at"}}
    result["frame_found"] = bool(item.get("frame"))
    result["frame_sequence"] = int(item.get("frame_sequence") or 0)
    result["frame_age_seconds"] = frame_age
    result["heartbeat_age_seconds"] = heartbeat_age
    result["pid_alive"] = bool(proc is not None and proc.poll() is None or (pid and _pid_alive(int(pid))))
    result["status"] = item.get("status") or "STARTING"
    return result


def _check_worker_token(request: Request) -> None:
    supplied = request.headers.get("x-qp-stream-token", "")
    if not secrets.compare_digest(supplied, STREAM_INTERNAL_TOKEN):
        raise HTTPException(403, "Invalid internal stream-worker token.")


def _normalise_channel(body: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    name = str(body.get("name") or (existing or {}).get("name") or "").strip()
    if len(name) < 2 or len(name) > 100:
        raise ValueError("Channel name must contain 2–100 characters.")
    channel_id = str(body.get("id") or (existing or {}).get("id") or slugify_channel(name)).strip().lower()
    if not CHANNEL_ID_RE.fullmatch(channel_id):
        raise ValueError("Channel ID must use 2–40 lowercase letters, numbers or hyphens.")
    categories = normalise_categories(body.get("categories", (existing or {}).get("categories", ["NSE_OPTIONS"])))
    raw_url = body.get("url", (existing or {}).get("url", "")) or ""
    url = validate_youtube_url(raw_url) if str(raw_url).strip() else ""
    underlying = str(body.get("default_underlying") or (existing or {}).get("default_underlying") or "NIFTY").upper()
    if underlying not in {"NIFTY", "BANKNIFTY"}:
        raise ValueError("NSE underlying must be NIFTY or BANKNIFTY.")
    mt5_symbol = str(body.get("default_mt5_symbol") or (existing or {}).get("default_mt5_symbol") or "XAUUSD").strip().upper()
    if not SYMBOL_RE.fullmatch(mt5_symbol):
        raise ValueError("MT5 symbol must contain only letters, numbers, dot, underscore, slash or dash.")
    return {
        "id": channel_id, "name": name, "categories": categories, "url": url,
        "default_underlying": underlying, "default_mt5_symbol": mt5_symbol,
        "source_note": str(body.get("source_note") or (existing or {}).get("source_note") or "User-added channel")[:180],
    }



@router.get("/discovery/status")
def youtube_discovery_status():
    from youtube_live_scheduler import get_discovery_state
    state = get_discovery_state()
    state["catalog_count"] = len(_all_channels())
    state["active_count"] = _active_count()
    state["active_limit"] = 1
    return state


@router.post("/discovery/custom-query")
async def youtube_discovery_custom_query(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON object with a custom search query.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object with a custom search query.")
    from youtube_live_scheduler import set_custom_query
    try:
        return set_custom_query(str(body.get("query") or ""))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/discovery/scan-now")
async def youtube_discovery_scan_now():
    from youtube_live_scheduler import scan_once
    return await scan_once()


@router.post("/search-live")
async def search_live_endpoint(request: Request):
    """Find currently broadcasting public YouTube videos for an operator query."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON object with a search query.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object with a search query.")
    query = str(body.get("query") or "").strip()
    try:
        results = await search_live_streams(query, body.get("limit", 10))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))
    return {"ok": True, "query": " ".join(query.split()), "count": len(results),
            "results": results, "live_only": True}

@router.get("/catalog")
def get_catalog():
    channels = _all_channels()
    return {"channels": channels, "count": len(channels), "max_channels": MAX_CHANNELS}


@router.post("/channels")
async def upsert_channel(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON channel object.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON channel object.")
    try:
        existing_id = str(body.get("id") or "").strip().lower()
        channel = _normalise_channel(body, _channel_by_id(existing_id) if existing_id else None)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    current_ids = {item["id"] for item in _all_channels()}
    if channel["id"] not in current_ids and len(current_ids) >= MAX_CHANNELS:
        raise HTTPException(409, "Channel catalogue is full (maximum 50). Remove a channel before adding another.")
    try:
        _save_override(channel)
    except OSError:
        raise HTTPException(500, "Could not persist the channel list. Check backend directory permissions.")
    return {"ok": True, "channel": channel, "count": len(_all_channels()), "max_channels": MAX_CHANNELS}


@router.delete("/channels/{channel_id}")
def delete_channel(channel_id: str):
    if not CHANNEL_ID_RE.fullmatch(channel_id):
        raise HTTPException(422, "Invalid channel ID.")
    with _LOCK:
        if any(item.get("channel_id") == channel_id and item.get("status") not in {"STOPPED", "ERROR"} for item in _SESSIONS.values()):
            raise HTTPException(409, "Stop this channel's active stream before removing it.")
        if not _channel_by_id(channel_id):
            raise HTTPException(404, "Channel not found.")
        current = _read_json(RUNTIME_CATALOG, {})
        if not isinstance(current, dict):
            current = {}
        current[channel_id] = {"id": channel_id, "deleted": True}
        try:
            _write_json(RUNTIME_CATALOG, current)
        except OSError:
            raise HTTPException(500, "Could not update the local channel catalogue.")
    return {"ok": True, "count": len(_all_channels())}


@router.post("/settings")
async def set_settings(request: Request):
    try:
        body = await request.json()
        limit = int(body.get("active_limit"))
    except Exception:
        raise HTTPException(422, "This PC supports exactly one active feed worker.")
    if not 1 <= limit <= MAX_ACTIVE_STREAMS:
        raise HTTPException(422, "This PC supports exactly one active feed worker.")
    with _LOCK:
        active = _active_count()
        if limit < active:
            raise HTTPException(409, f"There are {active} active streams. Stop streams before lowering the limit below the active count.")
        _write_json(RUNTIME_SETTINGS, {"active_limit": limit})
    return {"ok": True, "active_limit": _active_limit(), "active_count": _active_count()}


@router.post("/start")
async def start_stream(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON start request.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON start request.")
    channel_id = str(body.get("channel_id") or "").strip().lower()
    market_type = str(body.get("market_type") or "").strip().upper()
    if market_type not in ALLOWED_CATEGORIES:
        raise HTTPException(422, "Choose NSE_OPTIONS or MT5.")
    channel = _channel_by_id(channel_id)
    if not channel:
        raise HTTPException(404, "Save this channel before starting it.")
    if market_type not in channel.get("categories", []):
        raise HTTPException(422, "This channel is not assigned to the selected category.")
    url = str(body.get("url") or channel.get("url") or "").strip()
    auto_discovery = body.get("auto_discovery") is True
    try:
        url = validate_youtube_url(url)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    underlying = str(body.get("underlying") or channel.get("default_underlying") or "NIFTY").upper()
    if underlying not in {"NIFTY", "BANKNIFTY"}:
        raise HTTPException(422, "Underlying must be NIFTY or BANKNIFTY.")
    mt5_symbol = str(body.get("mt5_symbol") or channel.get("default_mt5_symbol") or "XAUUSD").strip().upper()
    if not SYMBOL_RE.fullmatch(mt5_symbol):
        raise HTTPException(422, "Invalid MT5 symbol.")
    instance_id = instance_id_for(channel_id, market_type)
    with _LOCK:
        existing = _SESSIONS.get(instance_id)
        if existing:
            proc = existing.get("process")
            if (proc is not None and proc.poll() is None) or (existing.get("pid") and _pid_alive(int(existing["pid"]))):
                return {"ok": True, "already_running": True, "stream": _session_status(existing)}
        active, limit = _active_count(), _active_limit()
        if active >= limit:
            raise HTTPException(429, f"Active stream limit reached ({active}/{limit}). The hard active-worker maximum is 1; raise it gradually only when your device and Gemini quota can sustain it.")
        log_path = ROOT / f".multi_stream_{instance_id}.log"
        api_base = os.getenv("QUANT_PILOT_API_BASE", "http://127.0.0.1:8000").rstrip("/")
        command = [
            sys.executable, "-u", str(ROOT / "stream_ingest.py"),
            "--url", url, "--api-base", api_base,
            "--source-asset", underlying if market_type == "NSE_OPTIONS" else mt5_symbol,
            "--underlying", underlying, "--market-type", market_type,
            "--mt5-symbol", mt5_symbol, "--stream-id", instance_id,
            "--channel-name", str(channel.get("name") or channel_id)[:100],
            "--fps", os.getenv("QP_MULTI_STREAM_FPS", "0.25"),
            "--gemini-fps", os.getenv("QP_MULTI_GEMINI_FPS", "0.5"),
            "--max-side", os.getenv("QP_MULTI_MAX_SIDE", "960"),
            "--jpeg-quality", os.getenv("QP_MULTI_JPEG_QUALITY", "78"),
            "--review-seconds", os.getenv("QP_MULTI_REVIEW_SECONDS", "15"),
        ]
        env = os.environ.copy()
        env["QP_STREAM_INTERNAL_TOKEN"] = STREAM_INTERNAL_TOKEN
        try:
            with log_path.open("ab") as log_file:
                proc = subprocess.Popen(command, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=log_file,
                                        stderr=subprocess.STDOUT, env=env, **({"creationflags": (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0))} if os.name == "nt" else {"start_new_session": True}))
        except OSError as exc:
            raise HTTPException(500, f"Could not start stream worker: {type(exc).__name__}: {exc}")
        item = {
            "stream_id": instance_id, "channel_id": channel_id, "channel_name": channel.get("name"),
            "market_type": market_type, "url": url, "source_asset": underlying if market_type == "NSE_OPTIONS" else mt5_symbol,
            "underlying": underlying, "mt5_symbol": mt5_symbol, "status": "STARTING",
            "started_at": datetime.now(timezone.utc).isoformat(), "pid": proc.pid, "process": proc,
            "frames_read": 0, "frames_uploaded": 0, "audio_chunks": 0, "ai_connected": False,
            "last_decision": "WAIT", "last_confidence": 0, "last_review": None, "latest_transcript": "",
            "frame": None, "frame_sequence": 0, "frame_at": 0.0, "heartbeat_at": 0.0,
            "last_error": "", "log_file": log_path.name,
            "auto_discovery": auto_discovery,
            "auto_discovery_video_id": str(body.get("auto_discovery_video_id") or ""),
            "auto_discovery_video_url": str(body.get("auto_discovery_video_url") or ""),
            "auto_discovery_channel_url": str(body.get("auto_discovery_channel_url") or channel.get("url") or ""),
        }
        _PROCESSES[instance_id] = proc
        _SESSIONS[instance_id] = item
    if url != channel.get("url") and not auto_discovery:
        try:
            _save_override(dict(channel, url=url))
        except OSError:
            pass
    return {"ok": True, "already_running": False, "stream": _session_status(item),
            "active_count": _active_count(), "active_limit": _active_limit()}


def _stop_instance(instance_id: str) -> dict[str, Any]:
    item = _SESSIONS.get(instance_id)
    if not item:
        raise HTTPException(404, "Stream instance not found.")
    proc = item.get("process")
    try:
        if proc is not None and proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6, check=False)
                proc.wait(timeout=3)
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
        elif item.get("pid"):
            pid = int(item["pid"])
            if _pid_alive(pid) and _is_ingest_pid(pid):
                if os.name == "nt":
                    subprocess.run(["taskkill.exe", "/PID", str(pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6, check=False)
                else:
                    os.kill(pid, signal.SIGTERM)
                    for _ in range(20):
                        if not _pid_alive(pid):
                            break
                        time.sleep(0.1)
                    if _pid_alive(pid) and _is_ingest_pid(pid):
                        os.kill(pid, signal.SIGKILL)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        item["last_error"] = "Worker stop signal could not be confirmed."
    item["status"] = "STOPPED"
    item["ai_connected"] = False
    item["stopped_at"] = datetime.now(timezone.utc).isoformat()
    return _session_status(item)


@router.post("/instances/{instance_id}/stop")
def stop_stream(instance_id: str):
    with _LOCK:
        return {"ok": True, "stream": _stop_instance(instance_id)}


@router.post("/stop-all")
def stop_all_streams():
    with _LOCK:
        stopped = [_stop_instance(key) for key, item in list(_SESSIONS.items()) if item.get("status") not in {"STOPPED", "ERROR"}]
        return {"ok": True, "stopped": len(stopped), "streams": stopped}


@router.get("/status")
def get_stream_status():
    with _LOCK:
        streams = [_session_status(item) for item in _SESSIONS.values()]
        streams.sort(key=lambda item: (item.get("market_type", ""), item.get("channel_name", "")))
        return {"streams": streams, "active_count": _active_count(), "active_limit": _active_limit(),
                "max_channels": MAX_CHANNELS, "registered_count": len(_all_channels())}


@router.post("/instances/{instance_id}/heartbeat")
async def stream_heartbeat(instance_id: str, request: Request):
    _check_worker_token(request)
    if not SESSION_ID_RE.fullmatch(instance_id):
        raise HTTPException(422, "Invalid stream instance ID.")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid heartbeat JSON.")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Heartbeat must be a JSON object.")
    with _LOCK:
        item = _SESSIONS.get(instance_id)
        if item is None:
            suffix = "-mt5" if instance_id.endswith("-mt5") else "-nse_options"
            channel_id = instance_id[:-len(suffix)]
            channel = _channel_by_id(channel_id)
            if not channel:
                raise HTTPException(404, "Unknown stream instance.")
            market_type = "MT5" if suffix == "-mt5" else "NSE_OPTIONS"
            item = {"stream_id": instance_id, "channel_id": channel_id, "channel_name": channel.get("name"),
                    "market_type": market_type, "url": channel.get("url", ""), "status": "CONNECTING", "pid": 0,
                    "process": None, "frames_read": 0, "frames_uploaded": 0, "audio_chunks": 0,
                    "ai_connected": False, "last_decision": "WAIT", "last_confidence": 0, "last_review": None,
                    "latest_transcript": "", "frame": None, "frame_sequence": 0, "frame_at": 0.0,
                    "heartbeat_at": 0.0, "last_error": ""}
            _SESSIONS[instance_id] = item
        item["heartbeat_at"] = time.time()
        item["pid"] = int(payload.get("pid") or item.get("pid") or 0)
        for key in ("frames_read", "frames_uploaded", "audio_chunks"):
            try:
                item[key] = max(0, min(10**9, int(payload.get(key) or 0)))
            except (TypeError, ValueError):
                item[key] = 0
        item["ai_connected"] = bool(payload.get("ai_connected", False))
        item["last_decision"] = str(payload.get("last_decision") or item.get("last_decision") or "WAIT")[:20]
        try:
            item["last_confidence"] = max(0, min(100, int(payload.get("last_confidence") or item.get("last_confidence") or 0)))
        except (TypeError, ValueError):
            item["last_confidence"] = 0
        item["status_text"] = str(payload.get("status") or "Running")[:180]
        item["last_error"] = str(payload.get("last_error") or "")[:240]
        item["status"] = "STOPPED" if item["status_text"].lower().startswith("stopped") else ("LIVE" if item["ai_connected"] else "CONNECTING")
    return {"ok": True, "received_at": datetime.now(timezone.utc).isoformat()}


@router.post("/instances/{instance_id}/frame")
async def stream_frame(instance_id: str, request: Request):
    _check_worker_token(request)
    if not SESSION_ID_RE.fullmatch(instance_id):
        raise HTTPException(422, "Invalid stream instance ID.")
    if "image/jpeg" not in request.headers.get("content-type", "").lower():
        raise HTTPException(415, "Expected image/jpeg.")
    frame = await request.body()
    if not frame or len(frame) > 2_000_000 or not (frame.startswith(b"\xff\xd8") and frame.endswith(b"\xff\xd9")):
        raise HTTPException(400, "Invalid JPEG frame (empty, incomplete or over 2 MB).")
    with _LOCK:
        item = _SESSIONS.get(instance_id)
        if item is None:
            raise HTTPException(404, "Stream instance is not registered.")
        item["frame"] = bytes(frame)
        item["frame_at"] = time.time()
        item["frame_sequence"] = int(item.get("frame_sequence") or 0) + 1
        item["frames_uploaded"] = max(int(item.get("frames_uploaded") or 0), int(item["frame_sequence"]))
        sequence = item["frame_sequence"]
    return {"ok": True, "sequence": sequence, "bytes": len(frame)}


@router.get("/instances/{instance_id}/frame.jpg")
def latest_stream_frame(instance_id: str):
    if not SESSION_ID_RE.fullmatch(instance_id):
        raise HTTPException(422, "Invalid stream instance ID.")
    with _LOCK:
        item = _SESSIONS.get(instance_id)
        frame = item.get("frame") if item else None
        sequence = int(item.get("frame_sequence") or 0) if item else 0
    if frame is None:
        raise HTTPException(404, "No frame received for this stream yet.")
    return Response(content=frame, media_type="image/jpeg", headers={
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache",
        "X-Stream-Sequence": str(sequence)})


@router.post("/instances/{instance_id}/event")
async def stream_event(instance_id: str, request: Request):
    _check_worker_token(request)
    if not SESSION_ID_RE.fullmatch(instance_id):
        raise HTTPException(422, "Invalid stream instance ID.")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid stream event JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Stream event must be a JSON object.")
    kind = str(body.get("kind") or "event")[:24]
    parsed = body.get("parsed") if isinstance(body.get("parsed"), dict) else {}
    with _LOCK:
        item = _SESSIONS.get(instance_id)
        if item is None:
            raise HTTPException(404, "Stream instance is not registered.")
        if kind == "transcript":
            item["latest_transcript"] = str(body.get("text") or "")[-1200:]
        if body.get("transcript"):
            item["latest_transcript"] = str(body.get("transcript") or "")[-1200:]
        if kind == "model":
            item["last_decision"] = str(parsed.get("decision") or "WAIT")[:20]
            try:
                item["last_confidence"] = max(0, min(100, int(parsed.get("confidence") or 0)))
            except (TypeError, ValueError):
                item["last_confidence"] = 0
            item["last_review"] = parsed
            item["last_review_at"] = time.time()
        elif kind == "error":
            item["last_error"] = str(body.get("text") or "Stream error")[:240]
    return {"ok": True}
