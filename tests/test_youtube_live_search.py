import sys
import json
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


def live_entry(video_id, rank, *, viewers=None, views=None, status="is_live", availability="public", channel=True):
    item = {
        "id": video_id, "title": f"Trading live {video_id}",
        "is_live": status == "is_live", "live_status": status,
        "availability": availability,
    }
    if channel:
        item["channel_url"] = f"https://www.youtube.com/@channel{rank}"
    if viewers is not None:
        item["concurrent_view_count"] = viewers
    if views is not None:
        item["view_count"] = views
    return item


class YouTubeLiveSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_current_public_live_results_are_returned(self):
        entries = [
            live_entry("live123", 1),
            live_entry("upcoming1", 2, viewers=8000, status="is_upcoming"),
            live_entry("replay1", 3, viewers=9000, status="was_live"),
            live_entry("private1", 4, viewers=9000, availability="private"),
            live_entry("nochannel1", 5, viewers=5000, channel=False),
            live_entry("live456", 6),
        ]
        fake = FakeProcess({"entries": entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)) as run:
            results = await search_live_streams("GOLD BTCUSD TRADING LIVE", 5)
        self.assertEqual([item["video_id"] for item in results], ["live123", "live456"])
        self.assertTrue(all(item["is_live"] is True for item in results))
        self.assertEqual(run.await_args.args[-1], "ytsearch30:GOLD BTCUSD TRADING LIVE")

    async def test_prefers_at_least_500_concurrent_viewers_and_returns_only_qualifiers(self):
        entries = [
            live_entry("below500", 1, viewers=499, views=9_000_000),
            live_entry("top", 2, viewers=4200, views=100_000),
            live_entry("middle", 3, viewers=1800, views=90_000),
            live_entry("threshold", 4, viewers=500, views=10_000),
            live_entry("upcoming", 5, viewers=90_000, status="is_upcoming"),
        ]
        fake = FakeProcess({"entries": entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            results = await search_live_streams("NIFTY LIVE", 5)
        self.assertEqual([item["video_id"] for item in results], ["top", "middle", "threshold"])
        self.assertEqual([item["live_viewers"] for item in results], [4200, 1800, 500])
        self.assertTrue(all(item["selection_reason"] == "500+ concurrent live viewers" for item in results))
        self.assertEqual([item["popularity_rank"] for item in results], [1, 2, 3])

    async def test_fallback_returns_top_five_by_live_popularity_when_none_reach_500(self):
        entries = [
            live_entry("rank1", 1, viewers=100, views=20_000),
            live_entry("rank2", 2, viewers=450, views=10_000),
            live_entry("rank3", 3, viewers=250, views=90_000),
            live_entry("rank4", 4, viewers=75, views=300_000),
            live_entry("rank5", 5, viewers=0, views=50_000),
            live_entry("rank6", 6, viewers=25, views=15_000),
        ]
        fake = FakeProcess({"entries": entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            results = await search_live_streams("FOREX GOLD LIVE", 100)
        self.assertEqual(len(results), 5)
        self.assertEqual([item["video_id"] for item in results], ["rank2", "rank3", "rank1", "rank4", "rank6"])
        self.assertTrue(all("no current live result reached 500 viewers" in item["selection_reason"] for item in results))
        self.assertTrue(all(item["live_viewers"] < 500 for item in results))

    async def test_lifetime_view_count_never_satisfies_live_viewer_threshold(self):
        entries = [live_entry("old-popular", 1, views=8_000_000), live_entry("less-popular", 2, views=10_000)]
        fake = FakeProcess({"entries": entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            results = await search_live_streams("GOLD LIVE", 5)
        self.assertEqual([item["video_id"] for item in results], ["old-popular", "less-popular"])
        self.assertTrue(all(item["live_viewers"] is None for item in results))
        self.assertTrue(all(item["view_count"] is not None for item in results))
        self.assertTrue(all("no current live result reached 500 viewers" in item["selection_reason"] for item in results))

    async def test_result_limit_is_clamped_to_five(self):
        entries = [live_entry(f"id{i}", i, viewers=100+i, views=5000-i) for i in range(15)]
        fake = FakeProcess({"entries": entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            results = await search_live_streams("NIFTY LIVE", 1000)
        self.assertEqual(len(results), 5)
        self.assertEqual([item["live_viewers"] for item in results], [114, 113, 112, 111, 110])

    async def test_empty_query_rejected_before_process(self):
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock()) as run:
            with self.assertRaises(ValueError):
                await search_live_streams(" ", 5)
        run.assert_not_awaited()

    async def test_command_failure_is_reported(self):
        fake = FakeProcess({}, code=1, stderr=b"network unavailable")
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            with self.assertRaisesRegex(RuntimeError, "YouTube live search failed"):
                await search_live_streams("FOREX GOLD LIVE", 5)


if __name__ == "__main__":
    unittest.main()
