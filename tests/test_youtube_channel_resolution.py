import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from youtube_channels import normalize_youtube_target, resolve_channel_name  # noqa: E402
try:
    from multi_stream_manager import validate_youtube_url  # noqa: E402
except ModuleNotFoundError:
    validate_youtube_url = None


class _FakeYtDlpProcess:
    def __init__(self, entries):
        self.returncode = 0
        self._stdout = json.dumps({"entries": entries}).encode("utf-8")

    async def communicate(self):
        return self._stdout, b""


class YouTubeAutoLiveTests(unittest.TestCase):
    def test_handle(self):
        self.assertEqual(normalize_youtube_target("@DeskLive"), ("https://www.youtube.com/@DeskLive/live", True))

    def test_no_scheme_channel_url(self):
        self.assertEqual(normalize_youtube_target("www.youtube.com/@DeskLive/streams"), ("https://www.youtube.com/@DeskLive/live", True))

    def test_channel_id(self):
        cid = "UC" + "a" * 22
        self.assertEqual(normalize_youtube_target(cid), (f"https://www.youtube.com/channel/{cid}/live", True))

    def test_name_is_searched(self):
        self.assertEqual(normalize_youtube_target("Desk Live"), (None, True))

    def test_video_url_is_retained(self):
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        self.assertEqual(normalize_youtube_target(url), (url, False))

    def test_non_youtube_host_rejected(self):
        with self.assertRaises(ValueError):
            normalize_youtube_target("https://example.com/channel")

    @unittest.skipIf(validate_youtube_url is None, "Run in the full QUANT PILOT repository to test manager integration.")
    def test_manager_accepts_handle_and_name(self):
        self.assertEqual(validate_youtube_url("@DeskLive"), "@DeskLive")
        self.assertEqual(validate_youtube_url("Desk Live"), "Desk Live")

    @unittest.skipIf(validate_youtube_url is None, "Run in the full QUANT PILOT repository to test manager integration.")
    def test_manager_normalises_host_without_scheme(self):
        self.assertEqual(validate_youtube_url("www.youtube.com/@DeskLive"), "https://www.youtube.com/@DeskLive")

    @unittest.skipIf(validate_youtube_url is None, "Run in the full QUANT PILOT repository to test manager integration.")
    def test_manager_rejects_search_page_and_other_host(self):
        for url in ("https://example.com/channel", "https://www.youtube.com/results?search_query=trading"):
            with self.assertRaises(ValueError):
                validate_youtube_url(url)

    @unittest.skipUnless((BACKEND / "stream_ingest.py").is_file(), "Run in the full QUANT PILOT checkout.")
    def test_worker_schedules_local_vision_and_guards_inactive_channels(self):
        source = (BACKEND / "stream_ingest.py").read_text(encoding="utf-8")
        self.assertEqual(source.count('review_task = asyncio.create_task(self.review_loop(), name="structured-review")'), 1)
        self.assertNotIn("stream-local-vision-review", source)
        self.assertIn("if is_channel and is_live is not True:", source)


class YouTubeExactChannelSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_unique_exact_channel_name_resolves_to_live_url(self):
        entries = [{
            "channel": "Desk Live", "channel_url": "https://www.youtube.com/@DeskLive",
            "channel_id": "UC" + "a" * 22,
        }]
        fake = _FakeYtDlpProcess(entries)
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            result = await resolve_channel_name("Desk Live")
        self.assertEqual(result, "https://www.youtube.com/@DeskLive/live")

    async def test_ambiguous_exact_names_are_rejected(self):
        entries = [
            {"channel": "Desk Live", "channel_url": "https://www.youtube.com/@DeskLiveOne"},
            {"channel": "Desk Live", "channel_url": "https://www.youtube.com/@DeskLiveTwo"},
        ]
        fake = _FakeYtDlpProcess(entries)
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            with self.assertRaisesRegex(RuntimeError, "More than one YouTube channel"):
                await resolve_channel_name("Desk Live")

    async def test_partial_channel_name_match_is_rejected(self):
        entries = [{"channel": "Desk Live Official", "channel_url": "https://www.youtube.com/@DeskLive"}]
        fake = _FakeYtDlpProcess(entries)
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            with self.assertRaisesRegex(RuntimeError, "No exact YouTube channel match"):
                await resolve_channel_name("Desk Live")


if __name__ == "__main__":
    unittest.main()
