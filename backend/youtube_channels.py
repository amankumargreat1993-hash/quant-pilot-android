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


def _optional_count(value: object) -> int | None:
    """Parse yt-dlp count metadata without treating unknown values as zero."""
    try:
        if value is None or isinstance(value, bool):
            return None
        count = int(value)
        return max(0, count)
    except (TypeError, ValueError, OverflowError):
        return None


async def search_live_streams(query: str, max_results: int = 5) -> list[dict[str, object]]:
    """Return up to five current public livestreams selected by live popularity.

    Prefer streams with >=500 concurrent viewers, ranked by current concurrent
    viewers. Only when *none* reach 500 do we fall back to the five most popular
    current-live results, using concurrent viewers and then lifetime view count.
    Historical view_count is never mistaken for current live viewers.
    """
    from datetime import datetime, timezone

    clean = " ".join(str(query or "").split())
    if len(clean) < 3 or len(clean) > 160:
        raise ValueError("Enter a YouTube search query between 3 and 160 characters.")
    try:
        limit = max(1, min(5, int(max_results)))
    except (TypeError, ValueError):
        limit = 5

    command = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--dump-single-json", "ytsearch30:" + clean]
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
    candidates: list[dict[str, object]] = []
    seen: set[str] = set()
    for search_rank, entry in enumerate(payload.get("entries") or [], start=1):
        if not isinstance(entry, dict):
            continue
        live_status = str(entry.get("live_status") or "").casefold()
        if not (entry.get("is_live") is True or live_status == "is_live"):
            continue
        if str(entry.get("availability") or "").casefold() != "public":
            continue
        video_id = str(entry.get("id") or "").strip()
        video_url = str(entry.get("webpage_url") or entry.get("original_url") or entry.get("url") or "").strip()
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
        live_viewers = _optional_count(entry.get("concurrent_view_count"))
        lifetime_views = _optional_count(entry.get("view_count"))
        candidates.append({
            "video_id": video_id[:32],
            "title": str(entry.get("title") or "YouTube livestream")[:200],
            "channel_name": str(entry.get("channel") or entry.get("uploader") or entry.get("creator") or "Unknown channel")[:120],
            "channel_url": channel_url[:500],
            "video_url": video_url[:500],
            "thumbnail": str(entry.get("thumbnail") or "")[:1000],
            "live_status": "is_live", "is_live": True,
            "live_viewers": live_viewers,
            "view_count": lifetime_views,
            "popularity_score": live_viewers if live_viewers is not None else (lifetime_views or 0),
            "search_rank": search_rank,
            "discovered_at": discovered,
        })

    # Only concurrent_view_count satisfies the 500-live-viewer threshold.
    qualified = [item for item in candidates
                 if isinstance(item.get("live_viewers"), int) and int(item["live_viewers"]) >= 500]
    if qualified:
        ranked = sorted(qualified, key=lambda item: (
            int(item.get("live_viewers") or 0), int(item.get("view_count") or 0),
            -int(item.get("search_rank") or 0)), reverse=True)
        reason = "500+ concurrent live viewers"
    else:
        # Popularity fallback: current viewers first, then total video views;
        # YouTube's original search order is the stable tie-break when counts
        # are unavailable or equal.
        ranked = sorted(candidates, key=lambda item: (
            int(item.get("live_viewers") or 0), int(item.get("view_count") or 0),
            -int(item.get("search_rank") or 0)), reverse=True)
        reason = "top five by popularity; no current live result reached 500 viewers"
    selected = ranked[:limit]
    for rank, item in enumerate(selected, start=1):
        item["popularity_rank"] = rank
        item["selection_reason"] = reason
    return selected
