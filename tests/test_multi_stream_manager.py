import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import multi_stream_manager as manager  # noqa: E402
from multi_stream_manager import (  # noqa: E402
    MAX_CHANNELS, MAX_ACTIVE_STREAMS, _active_limit, _all_channels, _resource_snapshot, instance_id_for, is_youtube_url,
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

    def test_active_stream_limit_supports_shared_multi_feed_capacity(self):
        self.assertEqual(MAX_ACTIVE_STREAMS, 10)
        with patch.object(manager, "_resource_snapshot", return_value={"capacity": 2}):
            self.assertEqual(_active_limit(), 2)
        with patch.object(manager, "_resource_snapshot", return_value={"capacity": 1}):
            self.assertEqual(_active_limit(), 1)

    def test_dead_popen_does_not_count_reused_unrelated_pid_as_active(self):
        class Exited:
            def poll(self): return 0
        with patch.dict(manager._SESSIONS, {
            "stale-worker": {"process": Exited(), "pid": 9999, "heartbeat_at": __import__("time").time()}
        }, clear=True), patch.object(manager, "_pid_alive", return_value=True), patch.object(manager, "_is_ingest_pid", return_value=False):
            self.assertEqual(manager._active_count(), 0)

    def test_pid_ownership_check_requires_project_path_and_is_cached(self):
        import sys
        from types import SimpleNamespace
        calls = []
        fake_psutil = SimpleNamespace(Process=lambda pid: SimpleNamespace(cmdline=lambda: calls.append(pid) or ["python", str(manager.ROOT / "stream_ingest.py")]))
        with patch.dict(sys.modules, {"psutil": fake_psutil}), patch.object(manager, "ROOT", Path("C:/QUANT-PILOT-WINDOWS/backend")):
            manager._PID_OWNERSHIP_CACHE.clear()
            self.assertTrue(manager._is_ingest_pid(4567))
            self.assertTrue(manager._is_ingest_pid(4567))
            self.assertEqual(calls, [4567])
            manager._PID_OWNERSHIP_CACHE.clear()
            fake_psutil.Process = lambda pid: SimpleNamespace(cmdline=lambda: ["python", "D:/other/stream_ingest.py"])
            self.assertFalse(manager._is_ingest_pid(4568))

    def test_pid_only_session_requires_process_ownership(self):
        item = {"process": None, "pid": 9999}
        with patch.object(manager, "_pid_alive", return_value=True), patch.object(manager, "_is_ingest_pid", return_value=False):
            self.assertFalse(manager._instance_is_alive(item))
            self.assertFalse(manager._session_status({**item, "status":"LIVE", "heartbeat_at":__import__("time").time()})["pid_alive"])

    def test_active_limit_reuses_supplied_resource_snapshot_without_resampling(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Path(temp_dir) / "settings.json"
            settings.write_text('{"schema_version":3,"active_limit":2}', encoding="utf-8")
            with patch.object(manager, "RUNTIME_SETTINGS", settings), patch.object(manager, "_resource_snapshot", side_effect=AssertionError("unexpected second resource sample")):
                self.assertEqual(manager._active_limit({"capacity":2}), 2)

    def test_active_count_tracks_two_independent_worker_sessions(self):
        class Running:
            def poll(self): return None
        with patch.dict(manager._SESSIONS, {
            "one-nse_options": {"process": Running(), "pid": 1001, "market_type":"NSE_OPTIONS"},
            "two-mt5": {"process": Running(), "pid": 1002, "market_type":"MT5"},
        }, clear=True):
            self.assertEqual(manager._active_count(), 2)
            self.assertEqual(manager._active_count("NSE_OPTIONS"), 1)
            self.assertEqual(manager._active_count("MT5"), 1)


    def test_legacy_one_feed_settings_migrate_to_ten_feed_ceiling(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Path(temp_dir) / "settings.json"
            settings.write_text('{"active_limit":1}', encoding="utf-8")
            with patch.object(manager, "RUNTIME_SETTINGS", settings), \
                 patch.object(manager, "_resource_snapshot", return_value={"capacity": 2}):
                self.assertEqual(_active_limit(), 2)
            import json
            saved = json.loads(settings.read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], 3)
            self.assertEqual(saved["active_limit"], 10)


    def test_sixth_feed_in_one_market_is_rejected_even_when_total_capacity_remains(self):
        class Request:
            async def json(self):
                return {"channel_id": "feed-channel", "market_type": "NSE_OPTIONS",
                        "url": "https://www.youtube.com/watch?v=stream123", "underlying": "NIFTY"}
        with patch.object(manager, "_channel_by_id", return_value={
                "id":"feed-channel", "name":"Feed channel", "categories":["NSE_OPTIONS"],
                "url":"", "default_underlying":"NIFTY", "default_mt5_symbol":"XAUUSD"}), \
             patch.object(manager, "_active_count", side_effect=lambda market=None: 5), \
             patch.object(manager, "_active_limit", return_value=10), \
             patch.object(manager.subprocess, "Popen") as popen:
            with self.assertRaises(Exception) as caught:
                __import__("asyncio").run(manager.start_stream(Request()))
        self.assertEqual(getattr(caught.exception, "status_code", None), 429)
        self.assertIn("NSE_OPTIONS feed quota reached", str(caught.exception))
        popen.assert_not_called()

    def test_resource_snapshot_reports_shared_model_lanes(self):
        profile = _resource_snapshot()
        self.assertGreaterEqual(profile["capacity"], 1)
        self.assertLessEqual(profile["capacity"], MAX_ACTIVE_STREAMS)
        self.assertIn("shared Qwen", profile["inference"])

    def test_adaptive_limit_falls_back_under_low_memory(self):
        with patch.object(manager, "_resource_snapshot", return_value={"capacity": 1}):
            self.assertEqual(_active_limit(), 1)

    def test_adaptive_limit_allows_ten_feed_ceiling_when_resources_allow(self):
        with patch.object(manager, "_resource_snapshot", return_value={"capacity": 10}):
            self.assertEqual(_active_limit(), 10)

    def test_adaptive_limit_is_limited_to_per_market_cap_only_at_start(self):
        with patch.dict(manager._SESSIONS, {
            "nse-one": {"process": type("P", (), {"poll": lambda self: None})(), "market_type":"NSE_OPTIONS"},
            "mt5-one": {"process": type("P", (), {"poll": lambda self: None})(), "market_type":"MT5"},
        }, clear=True):
            self.assertEqual(manager._active_count("NSE_OPTIONS"), 1)
            self.assertEqual(manager._active_count("MT5"), 1)

    def test_failed_worker_exposes_redacted_log_tail(self):
        class Exited:
            def poll(self): return 17
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = Path(temp_dir)
            log_name = ".multi_stream_test-nse_options.log"
            (root_path / log_name).write_text(
                "INFO worker starting\nERROR failed to resolve stream\nAuthorization: Bearer private-token-value\n",
                encoding="utf-8",
            )
            item = {"status": "STARTING", "process": Exited(), "pid": 0, "log_file": log_name}
            with patch.object(manager, "ROOT", root_path), patch.object(manager, "STREAM_INTERNAL_TOKEN", "private-token-value"):
                result = manager._session_status(item)
            self.assertEqual(result["status"], "ERROR")
            self.assertEqual(result["exit_code"], 17)
            self.assertIn("failed to resolve stream", result["worker_log_tail"])
            self.assertNotIn("private-token-value", result["worker_log_tail"])
            self.assertTrue(result["last_error"])

    def test_stop_all_includes_error_status_when_worker_process_is_still_alive(self):
        class Running:
            def poll(self): return None
        stopped_ids = []
        with patch.dict(manager._SESSIONS, {
            "failed-but-alive": {"status": "ERROR", "process": Running(), "pid": 12345},
            "dead-error": {"status": "ERROR", "process": None, "pid": 0},
        }, clear=True), patch.object(manager, "_stop_instance", side_effect=lambda key: stopped_ids.append(key) or {"status":"STOPPED"}):
            result = manager.stop_all_streams()
        self.assertEqual(result["stopped"], 1)
        self.assertEqual(stopped_ids, ["failed-but-alive"])

    def test_delete_channel_refuses_to_remove_error_labelled_live_worker(self):
        class Running:
            def poll(self): return None
        with patch.dict(manager._SESSIONS, {
            "channel-a-nse_options": {"channel_id":"channel-a", "status":"ERROR", "process":Running(), "pid":12345}
        }, clear=True), patch.object(manager, "_channel_by_id", return_value={"id":"channel-a"}):
            with self.assertRaises(Exception) as caught:
                manager.delete_channel("channel-a")
        self.assertIn("Stop this channel's active stream", str(caught.exception))

    def test_worker_log_tail_rejects_path_traversal(self):
        item = {"log_file": "../.multi_stream_secret"}
        self.assertEqual(manager._worker_log_tail(item), "")

    def test_service_worker_cache_version_invalidates_single_feed_dashboard_shell(self):
        worker = (manager.ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("quant-pilot-v6-adaptive-multistream-r1", worker)
        self.assertNotIn("quant-pilot-v5-7-0-shell-r2", worker)

    def test_dashboard_surfaces_query_errors_and_adaptive_feed_count(self):
        from pathlib import Path
        static = Path(manager.ROOT / "static")
        script = (static / "multi-streams.js").read_text(encoding="utf-8")
        self.assertIn("error.error", script)
        self.assertIn("active AI feeds:", script)
        self.assertIn("state.active_limit", script)
        self.assertIn("Worker startup diagnostics", script)
        self.assertIn("Retry stream", script)
        self.assertIn("const stoppableStatus = item => Boolean(item && item.pid_alive)", script)
        self.assertIn("const retryableStatus = item => !stoppableStatus(item)", script)

    def test_two_independent_worker_sessions_are_reported_as_two_active_feeds(self):
        class Running:
            def __init__(self, pid): self.pid = pid
            def poll(self): return None
        with patch.dict(manager._SESSIONS, {
            "first-nse_options": {"stream_id": "first-nse_options", "process": Running(1001), "pid": 1001, "market_type":"NSE_OPTIONS", "status": "LIVE", "started_at": "2026-12-18T00:00:00+00:00"},
            "second-mt5": {"stream_id": "second-mt5", "process": Running(1002), "pid": 1002, "market_type":"MT5", "status": "LIVE", "started_at": "2026-12-18T00:01:00+00:00"},
        }, clear=True), patch.object(manager, "_resource_snapshot", return_value={"capacity": 2, "physical_cores": 2, "memory_available_mb": 3500, "cpu_percent": 40.0}):
            status = manager.get_stream_status()
        self.assertEqual(status["active_count"], 2)
        self.assertEqual(status["active_limit"], 2)
        self.assertEqual(status["hardware_ceiling"], 2)
        self.assertEqual(status["max_active_streams"], 10)
        self.assertEqual(status["max_active_per_market"], 5)
        self.assertEqual(status["active_counts_by_market"], {"NSE_OPTIONS": 1, "MT5": 1})


if __name__ == "__main__":
    unittest.main()
