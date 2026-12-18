import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from youtube_channels import search_live_streams  # noqa: E402


class FakeProcess:
    def __init__(self, payload, code=0, stderr=b""):
        self.returncode = code
        self.payload = json.dumps(payload).encode("utf-8")
        self.stderr = stderr
        self.killed = False
    async def communicate(self):
        return self.payload, self.stderr
    def kill(self):
        self.killed = True
    async def wait(self):
        return None


class YouTubeLiveSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_current_public_live_results_are_returned(self):
        entries = [
            {"id":"live123", "title":"Gold live", "channel":"A", "channel_url":"https://www.youtube.com/@a", "is_live":True, "availability":"public"},
            {"id":"upcoming1", "title":"LIVE later", "channel":"B", "live_status":"is_upcoming", "availability":"public"},
            {"id":"replay1", "title":"Yesterday live", "channel":"C", "live_status":"was_live", "availability":"public"},
            {"id":"private1", "title":"Private live", "channel":"D", "is_live":True, "availability":"private"},
            {"id":"unknown1", "title":"Availability unknown", "channel":"E", "is_live":True, "availability":"public"},
            {"id":"nochannel1", "title":"No channel URL", "channel":"E2", "is_live":True, "availability":"public"},
            {"id":"live456", "title":"Nifty live", "channel":"F", "channel_url":"https://www.youtube.com/@f", "live_status":"is_live", "availability":"public"},
        ]
        fake = FakeProcess({"entries":entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)) as run:
            results = await search_live_streams("GOLD BTCUSD TRADING LIVE", 10)
        self.assertEqual([x["video_id"] for x in results], ["live123", "live456"])
        self.assertTrue(all(x["is_live"] is True for x in results))
        self.assertEqual(run.await_args.args[-1], "ytsearch15:GOLD BTCUSD TRADING LIVE")

    async def test_result_limit_is_clamped_to_ten(self):
        entries = [{"id":f"id{i}","title":"Live","channel_url":f"https://www.youtube.com/@channel{i}","is_live":True,"availability":"public"} for i in range(15)]
        fake = FakeProcess({"entries":entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            results = await search_live_streams("NIFTY LIVE", 1000)
        self.assertEqual(len(results), 10)

    async def test_empty_query_rejected_before_process(self):
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock()) as run:
            with self.assertRaises(ValueError):
                await search_live_streams(" ", 10)
        run.assert_not_awaited()

    async def test_command_failure_is_reported(self):
        fake = FakeProcess({}, code=1, stderr=b"network unavailable")
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            with self.assertRaisesRegex(RuntimeError, "YouTube live search failed"):
                await search_live_streams("FOREX GOLD LIVE", 10)


if __name__ == "__main__":
    unittest.main()
