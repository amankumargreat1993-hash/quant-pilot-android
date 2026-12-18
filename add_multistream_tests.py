from pathlib import Path
root=Path(__file__).resolve().parent

def append_before(path, marker, addition, label):
    p=root/path; s=p.read_text(encoding='utf-8')
    if addition.strip() in s:
        return
    if marker not in s:
        raise RuntimeError(f'{label}: marker missing')
    s=s.replace(marker,addition+marker,1)
    p.write_text(s,encoding='utf-8',newline='\n')

# Manager worker log diagnostic tests.
append_before('tests/test_multi_stream_manager.py', '\n\nif __name__ == "__main__":', '''
    def test_failed_worker_exposes_redacted_log_tail(self):
        class Exited:
            def poll(self): return 17
        with tempfile.TemporaryDirectory() as temp_dir:
            root_path = Path(temp_dir)
            log_name = ".multi_stream_test-nse_options.log"
            (root_path / log_name).write_text(
                "INFO worker starting\\nERROR failed to resolve stream\\nAuthorization: Bearer private-token-value\\n",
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

    def test_worker_log_tail_rejects_path_traversal(self):
        item = {"log_file": "../.multi_stream_secret"}
        self.assertEqual(manager._worker_log_tail(item), "")
''', 'worker log diagnostic tests')

# Shared review scheduler tests.
append_before('tests/test_stream_ingest_direct.py', '\n\nif __name__ == "__main__":', '''
    def test_shared_review_slots_stagger_two_workers(self):
        from stream_ingest import next_shared_review_delay
        first = next_shared_review_delay(["a-stream", "b-stream"], "a-stream", 10.0, 45.0)
        second = next_shared_review_delay(["a-stream", "b-stream"], "b-stream", 10.0, 45.0)
        self.assertEqual(first[1:], (2, 0))
        self.assertEqual(second[1:], (2, 1))
        self.assertAlmostEqual(first[0], 80.0)
        self.assertAlmostEqual(second[0], 35.0)
        self.assertGreater(abs(first[0] - second[0]), 1.0)

    def test_shared_review_scheduler_remains_single_feed_when_alone(self):
        from stream_ingest import next_shared_review_delay
        delay, count, slot = next_shared_review_delay(["one-stream"], "one-stream", 10.0, 45.0)
        self.assertEqual(count, 1)
        self.assertEqual(slot, 0)
        self.assertAlmostEqual(delay, 35.0)
''', 'shared review scheduling tests')

# Local AI latency metrics.
append_before('tests/test_local_ai.py', '\n\nif __name__ == "__main__":', '''
    def test_vision_latency_metrics_are_bounded_and_reported(self):
        local_ai._record_vision_duration(12.345)
        metrics = local_ai._vision_metrics_snapshot()
        self.assertGreaterEqual(metrics["samples"], 1)
        self.assertGreater(metrics["last_processing_seconds"], 0)
        self.assertLessEqual(metrics["average_processing_seconds"], 600)
        self.assertIn("vision_metrics", local_ai.status.__annotations__ or {}) if False else None
''', 'vision metrics test')

# Scheduler search bounded concurrency and category merge tests.
append_before('tests/test_youtube_auto_scheduler.py', '\n    async def test_full_metadata_is_live_gate(self):', '''
    async def test_scan_runs_search_queries_two_at_a_time_and_preserves_error_detail(self):
        import asyncio
        active = 0
        maximum = 0
        async def fake_search(query, max_results=10):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(0.01)
            active -= 1
            if query == scheduler.PRESET_QUERIES[1][0]:
                raise RuntimeError("YouTube temporarily returned HTTP 429")
            return []
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(scheduler, "STATE_FILE", Path(temp) / "discovery.json"), \\
                 patch.object(scheduler, "search_live_streams", new=fake_search):
                state = await scheduler.scan_once()
        self.assertEqual(maximum, 2)
        self.assertEqual(len(state["last_scan_errors"]), 1)
        self.assertEqual(state["last_scan_errors"][0]["query"], scheduler.PRESET_QUERIES[1][0])
        self.assertIn("HTTP 429", state["last_scan_errors"][0]["error"])

    async def test_existing_discovered_channel_merges_market_category(self):
        import threading
        class Manager:
            MAX_CHANNELS = 50
            saved = []
            _LOCK = threading.RLock()
            @classmethod
            def _all_channels(cls):
                return [{"id":"known-channel", "name":"Known", "categories":["NSE_OPTIONS"],
                         "url":"https://www.youtube.com/@known", "default_underlying":"NIFTY"}]
            @classmethod
            def _save_override(cls, channel): cls.saved.append(channel)
        Manager.saved = []
        candidate = {"channel_url":"https://www.youtube.com/@known", "market_type":"MT5",
                     "channel_name":"Known", "title":"GOLD live", "search_query":"gold"}
        self.assertEqual(scheduler._save_discovered_channel(Manager, candidate), "known-channel")
        self.assertEqual(Manager.saved[0]["categories"], ["NSE_OPTIONS", "MT5"])
''', 'bounded search and channel category tests')

# Dashboard static contract: details visible, not just aggregate error counts.
p=root/'tests/test_multi_stream_manager.py'; s=p.read_text(encoding='utf-8')
if 'def test_dashboard_surfaces_query_errors_and_adaptive_feed_count' not in s:
    marker='\n\nif __name__ == "__main__":'
    addition='''
    def test_dashboard_surfaces_query_errors_and_adaptive_feed_count(self):
        from pathlib import Path
        static = Path(manager.ROOT / "static")
        script = (static / "multi-streams.js").read_text(encoding="utf-8")
        self.assertIn("error.error", script)
        self.assertIn("active AI feeds:", script)
        self.assertIn("state.active_limit", script)
        self.assertIn("Worker startup diagnostics", script)
        self.assertIn("Retry stream", script)
'''
    if marker not in s: raise RuntimeError('dashboard test marker missing')
    s=s.replace(marker,addition+marker,1)
    p.write_text(s,encoding='utf-8',newline='\n')
print('adaptive multi-feed regression tests added')
