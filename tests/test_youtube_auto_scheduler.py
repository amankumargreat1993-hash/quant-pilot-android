import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sys
ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT / "backend" if (ROOT / "backend" / "youtube_live_scheduler.py").is_file() else ROOT
sys.path.insert(0, str(MODULE_DIR))
import youtube_live_scheduler as scheduler


class FakeProc:
    def __init__(self, payload, code=0):
        import json
        self.stdout = json.dumps(payload).encode("utf-8")
        self.stderr = b""
        self.returncode = code
    async def communicate(self):
        return self.stdout, self.stderr
    def kill(self):
        pass
    async def wait(self):
        return None


class YouTubeAutoSchedulerTests(unittest.IsolatedAsyncioTestCase):
    def test_preset_queries_are_exact_and_ordered(self):
        self.assertEqual([q for q, _ in scheduler.PRESET_QUERIES], [
            "NIFTY BANKNIFTY OPTION BUYING LIVE",
            "NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE",
            "GOLD BTCUSD TRADING LIVE",
            "FOREX GOLD BTCUSD TRADING LIVE",
        ])
        self.assertEqual(scheduler.POLL_SECONDS, 900)

    def test_classification_uses_result_title_not_search_query(self):
        q = "NIFTY BANKNIFTY OPTION BUYING LIVE"
        bank = scheduler._classify({"title": "BANKNIFTY option buying live", "channel_name": "B"}, q, "NSE_OPTIONS")
        nifty = scheduler._classify({"title": "NIFTY option buying live", "channel_name": "N"}, q, "NSE_OPTIONS")
        self.assertEqual(bank["underlying"], "BANKNIFTY")
        self.assertEqual(nifty["underlying"], "NIFTY")
        self.assertIsNone(scheduler._classify({"title": "Mixed NIFTY BANKNIFTY live"}, q, "NSE_OPTIONS"))

    def test_sensex_is_visible_but_not_mislabelled_as_nifty(self):
        item = scheduler._classify({"title": "SENSEX option buying live"},
                                   "NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE", "NSE_OPTIONS")
        self.assertEqual(item["market_type"], "UNSUPPORTED")
        self.assertIsNone(item["underlying"])

    def test_gold_and_btc_classification_uses_title(self):
        btc = scheduler._classify({"title": "BTCUSD scalping live"}, "GOLD BTCUSD TRADING LIVE", "MT5")
        gold = scheduler._classify({"title": "XAUUSD gold live"}, "FOREX GOLD BTCUSD TRADING LIVE", "MT5")
        ambiguous = scheduler._classify({"title": "Gold and BTCUSD live"}, "GOLD BTCUSD TRADING LIVE", "MT5")
        self.assertEqual(btc["mt5_symbol"], "BTCUSD")
        self.assertEqual(gold["mt5_symbol"], "XAUUSD")
        self.assertIsNone(ambiguous)

    def test_custom_query_is_persisted_and_included(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(scheduler, "STATE_FILE", Path(tmp) / "state.json"):
                scheduler.set_custom_query("my custom trading live")
                state = scheduler.get_discovery_state()
                queries = scheduler._query_list(state)
                self.assertEqual(state["custom_query"], "my custom trading live")
                self.assertIn(("my custom trading live", "NSE_OPTIONS"), queries)
                with self.assertRaises(ValueError):
                    scheduler.set_custom_query("x")

    async def test_full_metadata_is_live_gate(self):
        live = FakeProc({"is_live": True, "live_status": "is_live", "availability": "public"})
        with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=live)):
            self.assertTrue(await scheduler._check_live("https://www.youtube.com/@test/live"))
        ended = FakeProc({"is_live": False, "live_status": "was_live", "availability": "public"})
        with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=ended)):
            self.assertFalse(await scheduler._check_live("https://www.youtube.com/@test/live"))

    async def test_missing_availability_is_unknown_not_ended(self):
        uncertain = FakeProc({"is_live": True, "live_status": "is_live"})
        with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=uncertain)):
            with self.assertRaisesRegex(RuntimeError, "status remains UNKNOWN"):
                await scheduler._check_live("https://www.youtube.com/@test/live")

    async def test_missing_live_status_is_unknown_not_ended(self):
        uncertain = FakeProc({"title": "Channel page metadata only"})
        with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=uncertain)):
            with self.assertRaisesRegex(RuntimeError, "status remains UNKNOWN"):
                await scheduler._check_live("https://www.youtube.com/@test/live")

    async def test_unknown_state_does_not_retire_active_feed(self):
        import threading
        item = {"auto_discovery": True, "url": "https://www.youtube.com/@test", "channel_name": "Test channel", "status": "LIVE"}
        class Manager:
            _LOCK = threading.RLock()
            _SESSIONS = {"test-nse_options": item}
            stopped = False
            @staticmethod
            def _session_status(value):
                return {"status": value["status"]}
            @classmethod
            def _stop_instance(cls, session_id):
                cls.stopped = True
        state = {"active_auto_stream": None}
        with patch.object(scheduler, "_check_live", new=AsyncMock(side_effect=RuntimeError("status remains UNKNOWN"))):
            self.assertTrue(await scheduler._retire_ended_auto_feed(Manager, state))
        self.assertFalse(Manager.stopped)
        self.assertEqual(state["active_auto_stream"]["status"], "LIVE_STATE_UNKNOWN")

    async def test_auto_start_ingests_exact_video_and_preserves_channel_url(self):
        import threading
        class FakeRequest:
            def __init__(self, payload): self.payload = payload
            async def json(self): return self.payload
        class Manager:
            _LOCK = threading.RLock()
            _SESSIONS = {}
            payload = None
            @staticmethod
            def _active_count(): return 0
            @classmethod
            async def start_stream(cls, request):
                cls.payload = await request.json()
                cls._SESSIONS["channel-nse_options"] = {"auto_discovery": True, "url": cls.payload["url"]}
                return {"stream": {"stream_id": "channel-nse_options", "status": "STARTING"}}
        candidate = {
            "video_id": "verified-video-42", "video_url": "https://www.youtube.com/watch?v=verified-video-42",
            "channel_url": "https://www.youtube.com/@trustedchannel", "channel_id": "trusted-channel",
            "channel_name": "Trusted channel", "market_type": "NSE_OPTIONS", "underlying": "NIFTY",
            "search_query": "NIFTY BANKNIFTY OPTION BUYING LIVE",
        }
        state = {"latest_results": [candidate], "suppressed_video_ids": []}
        with patch.object(scheduler, "_check_live", new=AsyncMock(return_value=True)):
            self.assertTrue(await scheduler._start_first_auto_candidate(Manager, state))
        self.assertEqual(Manager.payload["url"], candidate["video_url"])
        self.assertEqual(Manager.payload["auto_discovery_channel_url"], candidate["channel_url"])
        self.assertTrue(Manager.payload["auto_discovery"])
        self.assertEqual(Manager._SESSIONS["channel-nse_options"]["url"], candidate["video_url"])

    async def test_active_feed_checks_exact_video_not_channel_live_page(self):
        import threading
        item = {"auto_discovery": True, "url": "https://www.youtube.com/@test",
                "auto_discovery_channel_url": "https://www.youtube.com/@test",
                "auto_discovery_video_url": "https://www.youtube.com/watch?v=old-video",
                "channel_name": "Test channel", "status": "LIVE"}
        class Manager:
            _LOCK = threading.RLock()
            _SESSIONS = {"test-nse_options": item}
            @staticmethod
            def _session_status(value):
                return {"status": value["status"]}
            @classmethod
            def _stop_instance(cls, session_id):
                item["status"] = "STOPPED"
        state = {"active_auto_stream": None}
        with patch.object(scheduler, "_check_live", new=AsyncMock(return_value=False)) as check:
            self.assertFalse(await scheduler._retire_ended_auto_feed(Manager, state))
        check.assert_awaited_once_with("https://www.youtube.com/watch?v=old-video")
        self.assertEqual(item["status"], "ENDED")

    async def test_manual_stop_suppresses_same_live_video(self):
        import threading
        item = {"auto_discovery": True, "url": "https://www.youtube.com/@test", "channel_name": "Test channel",
                "auto_discovery_video_id": "video-123", "status": "STOPPED"}
        class Manager:
            _LOCK = threading.RLock()
            _SESSIONS = {"test-nse_options": item}
            @staticmethod
            def _session_status(value):
                return {"status": "STOPPED"}
        state = {"active_auto_stream": {"stream_id": "test-nse_options"}}
        with patch.object(scheduler, "_check_live", new=AsyncMock(return_value=True)):
            self.assertFalse(await scheduler._retire_ended_auto_feed(Manager, state))
        self.assertIn("video-123", state["suppressed_video_ids"])
        self.assertIsNone(state["active_auto_stream"])

    async def test_failed_live_check_is_unknown_not_false(self):
        failed = FakeProc({}, code=1)
        with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=failed)):
            with self.assertRaisesRegex(RuntimeError, "status remains UNKNOWN"):
                await scheduler._check_live("https://www.youtube.com/@test/live")


if __name__ == "__main__":
    unittest.main()
