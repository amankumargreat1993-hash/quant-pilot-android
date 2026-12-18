"""Resolve YouTube channel references to their current public livestream."""
from __future__ import annotations
import asyncio
import json
import re
import sys
from urllib.parse import urlparse


def normalize_youtube_target(value: str) -> tuple[str | None, bool]:
    """Return (yt-dlp target or None for name search, is_channel)."""
    clean = str(value or "").strip().strip("'\"")
    if re.match(r"(?i)^(?:(?:www|m|music)\.)?youtube\.com/", clean):
        clean = clean.replace("'", "").replace('"', "")
    if not clean:
        raise ValueError("Enter a YouTube channel name, @handle, channel URL or livestream URL.")
    if re.fullmatch(r"@[A-Za-z0-9._-]{3,30}", clean):
        return f"https://www.youtube.com/{clean}/live", True
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", clean):
        return f"https://www.youtube.com/channel/{clean}/live", True
    if clean.startswith("//"):
        clean = "https:" + clean
    elif not re.match(r"(?i)^https?://", clean) and re.match(
        r"(?i)^(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be)/", clean
    ):
        clean = "https://" + clean
    if not re.match(r"(?i)^https?://", clean):
        return None, True
    parsed = urlparse(clean)
    host = (parsed.hostname or "").lower().rstrip(".")
    hosts = {
        "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
        "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",
    }
    if host not in hosts:
        raise ValueError("Only public YouTube channel and livestream URLs are supported.")
    segments = [part for part in parsed.path.split("/") if part]
    if host in {"youtu.be", "www.youtu.be"}:
        return clean, False
    if segments and (segments[0].startswith("@") or segments[0] in {"channel", "c", "user"}):
        if segments[0].startswith("@"):
            channel_path = "/" + segments[0]
        elif len(segments) >= 2:
            channel_path = "/" + segments[0] + "/" + segments[1]
        else:
            raise ValueError("The YouTube channel URL is incomplete.")
        live_path = channel_path + "/live"
        return "https://www.youtube.com" + live_path, True
    if segments and segments[0] in {"watch", "shorts", "embed", "v", "live"}:
        return clean, False
    raise ValueError("Use a YouTube @handle/channel URL, a video URL, or enter an exact channel name.")


def _normalise_label(value: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", str(value or "").casefold(), flags=re.UNICODE).split())


async def resolve_channel_name(channel_name: str) -> str:
    """Search yt-dlp and accept one exact, unambiguous channel-name match."""
    requested = _normalise_label(channel_name)
    if len(requested) < 2 or len(requested) > 100:
        raise RuntimeError("Enter a valid YouTube channel name, preferably its @handle.")
    command = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--flat-playlist",
               "--dump-single-json", "ytsearch10:" + channel_name.strip()]
    proc = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=45)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("YouTube channel search timed out. Enter the channel's @handle or URL.")
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", "replace")[-500:].strip()
        raise RuntimeError("Could not search YouTube for this channel. " + (detail or "Enter its @handle or URL."))
    try:
        payload = json.loads(stdout.decode("utf-8", "replace"))
    except Exception as exc:
        raise RuntimeError("YouTube channel search returned invalid metadata.") from exc
    candidates: dict[str, str] = {}
    for entry in payload.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        labels = {_normalise_label(str(entry.get(key) or "")) for key in ("channel", "uploader", "creator")}
        if requested not in labels:
            continue
        channel_url = str(entry.get("channel_url") or entry.get("uploader_url") or "").strip()
        channel_id = str(entry.get("channel_id") or entry.get("uploader_id") or "").strip()
        if channel_url:
            try:
                candidate, is_channel = normalize_youtube_target(channel_url)
            except ValueError:
                continue
            if candidate and is_channel:
                candidates[candidate] = candidate
        elif re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
            candidate = f"https://www.youtube.com/channel/{channel_id}/live"
            candidates[candidate] = candidate
    if not candidates:
        raise RuntimeError(
            f"No exact YouTube channel match was found for '{channel_name}'. "
            "Use the channel's @handle or full channel URL instead."
        )
    if len(candidates) != 1:
        raise RuntimeError(
            f"More than one YouTube channel is named '{channel_name}'. "
            "Use the intended channel's @handle or URL to disambiguate."
        )
    return next(iter(candidates.values()))


async def search_live_streams(query: str, max_results: int = 10) -> list[dict[str, object]]:
    """Return only explicitly public, currently-live YouTube search results.

    Full metadata (not flat playlist stubs) is required to validate live state.
    A title containing the word LIVE is never sufficient evidence.
    """
    from datetime import datetime, timezone

    clean = " ".join(str(query or "").split())
    if len(clean) < 3 or len(clean) > 160:
        raise ValueError("Enter a YouTube search query between 3 and 160 characters.")
    try:
        limit = max(1, min(10, int(max_results)))
    except (TypeError, ValueError):
        limit = 10

    command = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--dump-single-json", "ytsearch15:" + clean]
    proc = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("YouTube live search timed out. Check your connection and retry.")
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", "replace")[-600:].strip()
        raise RuntimeError("YouTube live search failed. " + (detail or "Check YouTube access and update yt-dlp."))
    try:
        payload = json.loads(stdout.decode("utf-8", "replace"))
    except Exception as exc:
        raise RuntimeError("YouTube returned invalid live-search metadata.") from exc

    discovered = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, object]] = []
    seen: set[str] = set()
    for entry in payload.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        live_status = str(entry.get("live_status") or "").casefold()
        if not (entry.get("is_live") is True or live_status == "is_live"):
            continue
        if str(entry.get("availability") or "").casefold() != "public":
            continue
        video_id = str(entry.get("id") or "").strip()
        video_url = str(entry.get("webpage_url") or entry.get("original_url") or "").strip()
        if not video_url and video_id:
            video_url = "https://www.youtube.com/watch?v=" + video_id
        if not video_url.startswith(("https://www.youtube.com/", "https://youtu.be/")) or video_url in seen:
            continue
        seen.add(video_url)
        channel_url = str(entry.get("channel_url") or entry.get("uploader_url") or "").strip()
        channel_id = str(entry.get("channel_id") or entry.get("uploader_id") or "").strip()
        if not channel_url and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
            channel_url = "https://www.youtube.com/channel/" + channel_id
        if not channel_url.startswith("https://www.youtube.com/"):
            # A watch URL without a stable channel URL cannot follow the next show.
            continue
        results.append({
            "video_id": video_id[:32],
            "title": str(entry.get("title") or "YouTube livestream")[:200],
            "channel_name": str(entry.get("channel") or entry.get("uploader") or entry.get("creator") or "Unknown channel")[:120],
            "channel_url": channel_url[:500],
            "video_url": video_url[:500],
            "thumbnail": str(entry.get("thumbnail") or "")[:1000],
            "live_status": "is_live", "is_live": True, "discovered_at": discovered,
        })
        if len(results) >= limit:
            break
    return results
