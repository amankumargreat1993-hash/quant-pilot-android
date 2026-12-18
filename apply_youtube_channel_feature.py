#!/usr/bin/env python3
"""Apply YouTube channel auto-live and final prompt update (idempotent)."""
from __future__ import annotations
import argparse
import datetime as dt
import re
import shutil
from pathlib import Path


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Expected one {label} anchor; found {count}. No files written.")
    return source.replace(old, new, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.repo.resolve()
    backend = root / "backend"
    worker_path = backend / "stream_ingest.py"
    manager_path = backend / "multi_stream_manager.py"
    for path in (worker_path, manager_path, root / "README.md"):
        if not path.is_file():
            raise SystemExit(f"Not a QUANT PILOT checkout: missing {path}")

    worker = worker_path.read_text(encoding="utf-8")
    import_line = "from youtube_channels import normalize_youtube_target, resolve_channel_name\n"
    if import_line not in worker:
        worker = replace_once(
            worker,
            "from presenter_commands import make_segment_id\n",
            "from presenter_commands import make_segment_id\n" + import_line,
            "YouTube helper import",
        )

    old_start = "\n".join([
        "    async def resolve_stream(self) -> StreamFormats:",
        "        parsed = urlparse(self.args.url)",
        '        host = (parsed.hostname or "").lower().rstrip(".")',
        "        youtube_hosts = {",
        '            "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",',
        '            "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",',
        "        }",
        '        if parsed.scheme not in {"http", "https"} or host not in youtube_hosts:',
        '            raise RuntimeError("Enter a full public YouTube URL (youtube.com or youtu.be).")',
        "        command = [",
        '            sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-playlist",',
        '            "--dump-single-json", "--format", FORMAT, self.args.url,',
        "        ]",
        '        LOG.info("Resolving the current YouTube livestream media URLs with yt-dlp...")',
        "",
    ])
    new_start = "\n".join([
        "    async def resolve_stream(self) -> StreamFormats:",
        "        try:",
        "            target, is_channel = normalize_youtube_target(self.args.url)",
        "        except ValueError as exc:",
        "            raise RuntimeError(str(exc)) from exc",
        "        if target is None:",
        "            target = await resolve_channel_name(self.args.url)",
        "            is_channel = True",
        "        self.resolved_source_url = target",
        "        command = [",
        '            sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-playlist",',
        '            "--dump-single-json", "--format", FORMAT, target,',
        "        ]",
        '        LOG.info("Resolving the current YouTube livestream (channel auto-resolve=%s)...", is_channel)',
        "",
    ])
    if "target, is_channel = normalize_youtube_target(self.args.url)" not in worker:
        worker = replace_once(worker, old_start, new_start, "YouTube channel/video resolver")

    old_live = """        if is_live is False:
            raise RuntimeError("This YouTube URL is not currently live. Start a live stream and retry.")
"""
    new_live = """        if is_channel and is_live is not True:
            raise RuntimeError(
                "The channel was found, but it has no currently active public livestream. "
                "QUANT PILOT will not select an old upload or scheduled stream."
            )
        if is_live is False:
            raise RuntimeError("This YouTube URL is not currently live. Start a live stream and retry.")
"""
    if "if is_channel and is_live is not True:" not in worker:
        worker = replace_once(worker, old_live, new_live, "channel live-only guard")

    # The existing run() method already owns one review_loop task across reconnects.
    # Do not schedule a second vision loop inside run_one_connection: that would
    # double local inference and duplicate review events on this low-resource PC.
    if "async def review_loop(self) -> None:" not in worker or 'review_task = asyncio.create_task(self.review_loop(), name="structured-review")' not in worker:
        raise RuntimeError("Expected the existing single structured review loop; no files written.")

    manager = manager_path.read_text(encoding="utf-8")
    old_validate = """def validate_youtube_url(value: str) -> str:
    clean = str(value or "").strip()
    if len(clean) > 500 or not is_youtube_url(clean):
        raise ValueError("Enter a full public YouTube channel/live/video URL, not a YouTube search-results page.")
    return clean
"""
    new_validate = """def validate_youtube_url(value: str) -> str:
    clean = str(value or "").strip().strip("'\\\"")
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
    if not re.match(r"(?i)^https?://", clean) and "/" not in clean and "\\\\" not in clean:
        if re.fullmatch(r"[A-Za-z0-9_ .,\'()&+!-]{2,100}", clean, flags=re.UNICODE):
            return clean
    raise ValueError("Enter a YouTube channel URL, @handle, exact channel name or public livestream URL.")
"""
    if "exact channel name or public livestream URL" not in manager:
        manager = replace_once(manager, old_validate, new_validate, "multi-stream channel input validator")

    multi_doc_path = root / "MULTI_STREAMS_ICMARKETS_MT5.md"
    if multi_doc_path.is_file():
        multi_doc = multi_doc_path.read_text(encoding="utf-8")
        marker = "## YouTube channel auto-live resolution"
        if marker not in multi_doc:
            multi_doc = multi_doc.rstrip() + "\n\n" + marker + "\n\n" + (Path(__file__).with_name("YOUTUBE_AUTO_LIVE_RESOLUTION.md").read_text(encoding="utf-8") if Path(__file__).with_name("YOUTUBE_AUTO_LIVE_RESOLUTION.md").is_file() else "The app accepts channel URLs, @handles, IDs and exact unique names, resolves only the current public LIVE broadcast, and refuses ambiguous/offline channels. See docs/YOUTUBE_AUTO_LIVE_RESOLUTION.md.") + "\n"

    readme_path = root / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    if "docs/YOUTUBE_AUTO_LIVE_RESOLUTION.md" not in readme:
        readme += "\n\n## YouTube channel auto-live resolution\n\nEnter a channel home URL, @handle, channel ID, or exact channel name in the existing source field. QUANT PILOT resolves the channel's current public livestream and re-resolves it after reconnect. Ambiguous names and channels without an active public livestream fail closed; direct public video URLs remain supported. See `docs/YOUTUBE_AUTO_LIVE_RESOLUTION.md`.\n"

    prompt_source = Path(__file__).with_name("MASTER_PROJECT_PROMPT.md")
    if not prompt_source.is_file():
        prompt_source = root / "MASTER_PROJECT_PROMPT.md"
    helper_source = Path(__file__).with_name("youtube_channels.py")
    if not helper_source.is_file():
        helper_source = backend / "youtube_channels.py"
    doc_source = Path(__file__).with_name("YOUTUBE_AUTO_LIVE_RESOLUTION.md")
    if not doc_source.is_file():
        doc_source = root / "docs" / "YOUTUBE_AUTO_LIVE_RESOLUTION.md"
    tests_source = Path(__file__).with_name("test_youtube_channel_resolution.py")
    if not tests_source.is_file():
        tests_source = root / "tests" / "test_youtube_channel_resolution.py"
    prompt = prompt_source.read_text(encoding="utf-8")
    helper = helper_source.read_text(encoding="utf-8")
    doc = doc_source.read_text(encoding="utf-8")
    tests = tests_source.read_text(encoding="utf-8")

    changes = {
        worker_path: worker,
        manager_path: manager,
        readme_path: readme,
        root / "MASTER_PROJECT_PROMPT.md": prompt,
        backend / "youtube_channels.py": helper,
        root / "docs" / "YOUTUBE_AUTO_LIVE_RESOLUTION.md": doc,
        root / "tests" / "test_youtube_channel_resolution.py": tests,
    }
    if multi_doc_path.is_file():
        changes[multi_doc_path] = multi_doc
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    for path in changes:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + f".pre-youtube-auto-live-{stamp}.bak"))
    for path, content in changes.items():
        path.write_text(content, encoding="utf-8", newline="\n")
    print("Installed YouTube channel auto-live, local vision scheduling, and consolidated master prompt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
