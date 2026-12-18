import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import multi_stream_manager as manager  # noqa: E402
from multi_stream_manager import (  # noqa: E402
    MAX_CHANNELS, MAX_ACTIVE_STREAMS, _active_limit, _all_channels, instance_id_for, is_youtube_url,
    normalise_categories, slugify_channel, validate_youtube_url,
)


class MultiStreamManagerTests(unittest.TestCase):
    def _static_catalogue(self):
        # User-saved channel additions/edits live in RUNTIME_CATALOG. They must
        # never change assertions about the shipped default catalogue. A real
        # Windows installation restores that file between installer retries.
        with tempfile.TemporaryDirectory() as temp_dir:
            isolated_runtime = Path(temp_dir) / "runtime-channels.json"
            with patch.object(manager, "RUNTIME_CATALOG", isolated_runtime):
                return _all_channels()

    def test_catalogue_is_under_50_and_has_requested_category_split(self):
        channels = self._static_catalogue()
        self.assertLessEqual(len(channels), MAX_CHANNELS)
        self.assertEqual(len(channels), 34)
        self.assertEqual(sum(c["categories"] == ["NSE_OPTIONS"] for c in channels), 13)
        self.assertEqual(sum(c["categories"] == ["MT5"] for c in channels), 20)
        self.assertEqual(sum(set(c["categories"]) == {"NSE_OPTIONS", "MT5"} for c in channels), 1)

    def test_shared_channel_appears_in_both_categories(self):
        shared = [c for c in self._static_catalogue() if c["id"] == "live-trading-with-karol"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(set(shared[0]["categories"]), {"NSE_OPTIONS", "MT5"})

    def test_saved_runtime_channels_do_not_change_static_category_baseline(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            runtime = Path(temp_dir) / "runtime-channels.json"
            runtime.write_text(
                '{"custom-user-channel":{"id":"custom-user-channel","name":"My Saved Channel",'
                '"categories":["NSE_OPTIONS"],"url":"https://www.youtube.com/@example/live"}}',
                encoding="utf-8",
            )
            with patch.object(manager, "RUNTIME_CATALOG", runtime):
                channels = _all_channels()
            self.assertEqual(len(channels), 35)
            self.assertLessEqual(len(channels), MAX_CHANNELS)
            self.assertEqual(sum(c["categories"] == ["NSE_OPTIONS"] for c in channels), 14)

    def test_youtube_validation_rejects_search_and_other_domains(self):
        self.assertTrue(is_youtube_url("https://www.youtube.com/@TRADINGCAFEINDIA/live"))
        self.assertTrue(is_youtube_url("https://youtube.com/watch?v=abc123"))
        self.assertTrue(is_youtube_url("https://youtu.be/abc123"))
        self.assertFalse(is_youtube_url("https://www.youtube.com/results?search_query=nifty"))
        self.assertFalse(is_youtube_url("https://example.com/live"))
        with self.assertRaises(ValueError):
            validate_youtube_url("https://www.youtube.com/results?search_query=nifty")

    def test_category_alias_and_session_id_are_deterministic(self):
        self.assertEqual(normalise_categories("BOTH"), ["NSE_OPTIONS", "MT5"])
        self.assertEqual(instance_id_for("trade-circuit", "MT5"), "trade-circuit-mt5")
        self.assertEqual(instance_id_for("trade-circuit", "NSE_OPTIONS"), "trade-circuit-nse_options")
        self.assertNotEqual(instance_id_for("trade-circuit", "MT5"), instance_id_for("trade-circuit", "NSE_OPTIONS"))
        with self.assertRaises(ValueError):
            normalise_categories(["CRYPTO"])

    def test_slug_is_stable(self):
        self.assertEqual(slugify_channel("The Chartistt LIVE!"), "the-chartistt-live")

    def test_active_stream_limit_is_hard_capped_at_one_for_low_resource_desktop(self):
        self.assertEqual(MAX_ACTIVE_STREAMS, 1)
        self.assertLessEqual(_active_limit(), MAX_ACTIVE_STREAMS)


if __name__ == "__main__":
    unittest.main()
