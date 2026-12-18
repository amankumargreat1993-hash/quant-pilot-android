import asyncio
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
import multi_stream_manager  # noqa: E402
import mt5_bridge  # noqa: E402
from presenter_instruction_store import record_instruction  # noqa: E402


class MultiStreamApiTests(unittest.TestCase):
    def test_dashboard_catalog_settings_and_mt5_demo_queue(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            async def idle_discovery_scheduler():
                await asyncio.Event().wait()

            patches = [
                patch.object(main, "DB_PATH", temp / "quant-pilot.sqlite3"),
                patch("youtube_live_scheduler.discovery_scheduler_loop", new=idle_discovery_scheduler),
                patch.object(mt5_bridge, "DB_PATH", temp / "quant-pilot.sqlite3"),
                patch.object(multi_stream_manager, "RUNTIME_CATALOG", temp / "channels.json"),
                patch.object(multi_stream_manager, "RUNTIME_SETTINGS", temp / "settings.json"),
                patch.object(multi_stream_manager, "STREAM_INTERNAL_TOKEN", "test-internal-worker-token"),
                patch.object(mt5_bridge, "_bridge_token", lambda: "test-mt5-bridge-token"),
                patch.dict(multi_stream_manager._SESSIONS, {}, clear=True),
            ]
            for item in patches:
                item.start()
            try:
                with TestClient(main.app) as client:
                    catalog = client.get("/api/multi-streams/catalog")
                    self.assertEqual(catalog.status_code, 200)
                    self.assertEqual(catalog.json()["count"], 34)
                    self.assertEqual(catalog.json()["max_channels"], 50)

                    with patch.object(multi_stream_manager, "_resource_snapshot", return_value={"capacity": 2, "physical_cores": 2, "inference": "shared Qwen + Whisper"}):
                        limit = client.post("/api/multi-streams/settings", json={"active_limit": 2})
                        self.assertEqual(limit.status_code, 200)
                        self.assertEqual(limit.json()["active_limit"], 2)
                        excessive = client.post("/api/multi-streams/settings", json={"active_limit": 11})
                        self.assertEqual(excessive.status_code, 422)

                    added = client.post("/api/multi-streams/channels", json={
                        "name": "My new shared channel", "categories": "BOTH", "url": "",
                        "default_underlying": "BANKNIFTY", "default_mt5_symbol": "XAUUSD.a",
                    })
                    self.assertEqual(added.status_code, 200)
                    self.assertEqual(set(added.json()["channel"]["categories"]), {"NSE_OPTIONS", "MT5"})
                    self.assertEqual(added.json()["count"], 35)

                    candidate_session = "test-mt5-session-0001"
                    trusted_review = {
                        "decision": "REVIEW_SIGNAL", "confidence": 95, "current_call": True,
                        "signal": {"symbol": "XAUUSD", "direction": "BUY", "entry": 2000,
                                   "stop_loss": 1990, "target": 2020},
                    }
                    multi_stream_manager._SESSIONS[candidate_session] = {
                        "stream_id": candidate_session, "market_type": "MT5",
                        "channel_name": "Test MT5 channel", "status": "LIVE",
                        "last_review": trusted_review, "last_review_at": time.time(),
                    }
                    # AI review alone is not sufficient to enter the execution queue.
                    review_only = client.post("/api/mt5/signals", json={
                        "source_session_id": candidate_session,
                    })
                    self.assertEqual(review_only.status_code, 422)

                    command = {
                        "session_id": candidate_session, "source_segment_id": "a" * 64,
                        "source_timestamp": "2026-12-17T04:00:00+00:00", "market_type": "MT5",
                        "source_asset": "XAUUSD", "command_type": "ENTRY", "command_confidence": 96,
                        "status": "VALIDATED", "valid": True, "explicit": True, "current": True,
                        "ambiguous": False, "contradictions": [], "evidence": ["Buy XAUUSD at 2000"],
                        "fingerprint": "f" * 64, "symbol": "XAUUSD", "direction": "BUY",
                        "entry_price": 2000, "stop_loss": 1990, "target": 2020,
                    }
                    instruction = record_instruction(command, mt5_bridge.DB_PATH)["instruction"]
                    candidate = {"source_session_id": candidate_session,
                                 "source_instruction_id": instruction["id"]}
                    forged = client.post("/api/mt5/signals", json={
                        "source_session_id": "fake-nse-session-0001",
                        "source_instruction_id": instruction["id"],
                    })
                    self.assertEqual(forged.status_code, 422)
                    unknown = client.post("/api/mt5/signals", json={
                        "source_session_id": candidate_session,
                        "source_instruction_id": "unknown-instruction-id",
                    })
                    self.assertEqual(unknown.status_code, 422)
                    created = client.post("/api/mt5/signals", json=candidate)
                    self.assertEqual(created.status_code, 200)
                    signal_id = created.json()["signal_id"]
                    listed_signal = client.get("/api/mt5/signals").json()["signals"][0]
                    self.assertEqual(listed_signal["symbol"], "XAUUSD")
                    self.assertEqual(listed_signal["channel_name"], "Test MT5 channel")
                    self.assertEqual(listed_signal["presenter_instruction_id"], instruction["id"])

                    duplicate = client.post("/api/mt5/signals", json=candidate)
                    self.assertEqual(duplicate.status_code, 200)
                    self.assertTrue(duplicate.json()["duplicate"])
                    self.assertEqual(duplicate.json()["signal_id"], signal_id)

                    no_manual_approval = client.post(f"/api/mt5/signals/{signal_id}/approve", json={"mode": "DEMO"})
                    self.assertEqual(no_manual_approval.status_code, 410)
                    self.assertTrue(created.json()["manual_approval_required"] is False)
                    self.assertEqual(listed_signal["status"], "READY")

                    bridge_headers = {"X-QP-MT5-Token": "test-mt5-bridge-token"}
                    wrong_broker = client.get("/api/mt5/bridge/next.txt", params={
                        "symbol": "XAUUSD", "account_mode": "DEMO",
                        "terminal_login": "12345", "terminal_server": "OtherBroker-Demo",
                    }, headers=bridge_headers)
                    self.assertEqual(wrong_broker.status_code, 423)
                    self.assertTrue(wrong_broker.text.startswith("LOCKED|"))
                    # Global emergency stop suppresses fresh MT5 entries too;
                    # clearing it releases the existing validated instruction.
                    stopped = client.post("/api/live/kill", json={})
                    self.assertEqual(stopped.status_code, 200)
                    halted_next = client.get("/api/mt5/bridge/next.txt", params={
                        "symbol": "XAUUSD", "account_mode": "DEMO",
                        "terminal_login": "12345", "terminal_server": "ICMarketsSC-Demo",
                    }, headers=bridge_headers)
                    self.assertEqual(halted_next.text, "EMPTY")
                    resumed = client.post("/api/live/resume", json={})
                    self.assertEqual(resumed.status_code, 200)
                    next_signal = client.get("/api/mt5/bridge/next.txt", params={
                        "symbol": "XAUUSD", "account_mode": "DEMO",
                        "terminal_login": "12345", "terminal_server": "ICMarketsSC-Demo",
                    }, headers=bridge_headers)
                    self.assertEqual(next_signal.status_code, 200)
                    self.assertTrue(next_signal.text.startswith("ENTRY|" + signal_id + "|XAUUSD|BUY|"))
                    placed = client.post("/api/mt5/bridge/result", headers=bridge_headers, json={
                        "signal_id": signal_id, "status": "PLACED", "ticket": 987654,
                        "volume": 0.01, "fill_price": 0, "retcode": 10008,
                        "message": "Broker accepted, fill not yet confirmed.",
                        "terminal_server": "ICMarketsSC-Demo", "account_mode": "DEMO",
                    })
                    self.assertEqual(placed.status_code, 200)
                    queue_after_placed = client.get("/api/mt5/signals").json()
                    queued_item = next(row for row in queue_after_placed["signals"] if row["id"] == signal_id)
                    self.assertEqual(queued_item["status"], "PLACED")
                    pending_instruction = client.get("/api/presenter/instructions?limit=10").json()["instructions"]
                    queued_ledger = next(row for row in pending_instruction if row["id"] == instruction["id"])
                    self.assertEqual(queued_ledger["status"], "EXECUTING")
                    final_fill = client.post("/api/mt5/bridge/result", headers=bridge_headers, json={
                        "signal_id": signal_id, "status": "EXECUTED", "ticket": 987655,
                        "volume": 0.01, "fill_price": 2000.2, "retcode": 10009,
                        "message": "Demo fill confirmed with protective stops.",
                        "terminal_server": "ICMarketsSC-Demo", "account_mode": "DEMO",
                    })
                    self.assertEqual(final_fill.status_code, 200)
                    final_queue_item = next(row for row in client.get("/api/mt5/signals").json()["signals"] if row["id"] == signal_id)
                    self.assertEqual(final_queue_item["status"], "EXECUTED")
                    final_ledger = next(row for row in client.get("/api/presenter/instructions?limit=10").json()["instructions"] if row["id"] == instruction["id"])
                    self.assertEqual(final_ledger["status"], "EXECUTED")

                    bridge_status = client.get("/api/mt5/status")
                    self.assertEqual(bridge_status.status_code, 200)
                    self.assertTrue(bridge_status.json()["real_execution_released"])

                    # Each channel owns its own frame; the dashboard cannot read another channel's image.
                    stream_id = "my-new-channel-mt5"
                    multi_stream_manager._SESSIONS[stream_id] = {
                        "stream_id": stream_id, "channel_id": "my-new-channel", "channel_name": "My channel",
                        "market_type": "MT5", "status": "CONNECTING", "pid": 0, "process": None,
                        "frames_read": 0, "frames_uploaded": 0, "audio_chunks": 0,
                        "ai_connected": False, "last_decision": "WAIT", "last_confidence": 0,
                        "last_review": None, "latest_transcript": "", "frame": None,
                        "frame_sequence": 0, "frame_at": 0.0, "heartbeat_at": 0.0, "last_error": "",
                    }
                    headers = {"X-QP-Stream-Token": "test-internal-worker-token", "Content-Type": "image/jpeg"}
                    frame = b"\xff\xd8synthetic-frame\xff\xd9"
                    posted = client.post(f"/api/multi-streams/instances/{stream_id}/frame", content=frame, headers=headers)
                    self.assertEqual(posted.status_code, 200)
                    latest = client.get(f"/api/multi-streams/instances/{stream_id}/frame.jpg")
                    self.assertEqual(latest.content, frame)
                    event = client.post(f"/api/multi-streams/instances/{stream_id}/event", headers={"X-QP-Stream-Token": "test-internal-worker-token"},
                        json={"kind":"model","parsed":{"decision":"REVIEW_SIGNAL","confidence":96,"current_call":True,
                              "signal":{"symbol":"XAUUSD","direction":"BUY","entry":2000,"stop_loss":1990,"target":2020}},
                              "transcript":"Buy XAUUSD at 2000, SL 1990, TP 2020"})
                    self.assertEqual(event.status_code, 200)
                    status = client.get("/api/multi-streams/status").json()
                    selected = next(item for item in status["streams"] if item["stream_id"] == stream_id)
                    self.assertEqual(selected["last_decision"], "REVIEW_SIGNAL")
                    self.assertEqual(selected["latest_transcript"], "Buy XAUUSD at 2000, SL 1990, TP 2020")
            finally:
                for item in reversed(patches):
                    item.stop()


class MultiStreamConcurrentStartTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_endpoint_launches_two_workers_when_resource_ceiling_is_two(self):
        import json
        import tempfile
        from types import SimpleNamespace

        class FakeProcess:
            _next_pid = 7000
            def __init__(self, *args, **kwargs):
                type(self)._next_pid += 1
                self.pid = type(self)._next_pid
            def poll(self): return None

        class FakeRequest:
            def __init__(self, payload): self.payload = payload
            async def json(self): return dict(self.payload)

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            (temp / "catalog.json").write_text("[]", encoding="utf-8")
            (temp / "channels.json").write_text(json.dumps({
                "stream-alpha": {"id":"stream-alpha", "name":"Stream Alpha", "categories":["NSE_OPTIONS"], "url":"https://www.youtube.com/@alpha/live", "default_underlying":"NIFTY", "default_mt5_symbol":"XAUUSD"},
                "stream-beta": {"id":"stream-beta", "name":"Stream Beta", "categories":["MT5"], "url":"https://www.youtube.com/@beta/live", "default_underlying":"NIFTY", "default_mt5_symbol":"XAUUSD"},
                "stream-gamma": {"id":"stream-gamma", "name":"Stream Gamma", "categories":["MT5"], "url":"https://www.youtube.com/@gamma/live", "default_underlying":"NIFTY", "default_mt5_symbol":"BTCUSD"},
            }), encoding="utf-8")
            (temp / "settings.json").write_text('{"schema_version":3,"active_limit":2}', encoding="utf-8")
            patches = [
                patch.object(multi_stream_manager, "ROOT", temp),
                patch.object(multi_stream_manager, "STATIC_CATALOG", temp / "catalog.json"),
                patch.object(multi_stream_manager, "RUNTIME_CATALOG", temp / "channels.json"),
                patch.object(multi_stream_manager, "RUNTIME_SETTINGS", temp / "settings.json"),
                patch.object(multi_stream_manager, "_resource_snapshot", return_value={"capacity":2, "physical_cores":2, "cpu_percent":25.0, "memory_available_mb":3500}),
                patch.object(multi_stream_manager.subprocess, "Popen", side_effect=FakeProcess),
                patch.dict(multi_stream_manager._SESSIONS, {}, clear=True),
                patch.dict(multi_stream_manager._PROCESSES, {}, clear=True),
            ]
            for patcher in patches: patcher.start()
            try:
                first = await multi_stream_manager.start_stream(FakeRequest({"channel_id":"stream-alpha", "market_type":"NSE_OPTIONS"}))
                second = await multi_stream_manager.start_stream(FakeRequest({"channel_id":"stream-beta", "market_type":"MT5"}))
                self.assertEqual(first["active_limit"], 2)
                self.assertEqual(first["active_count"], 1)
                self.assertEqual(second["active_count"], 2)
                self.assertEqual(multi_stream_manager._active_count(), 2)
                self.assertEqual(len(multi_stream_manager._SESSIONS), 2)
                from fastapi import HTTPException
                with self.assertRaises(HTTPException) as caught:
                    await multi_stream_manager.start_stream(FakeRequest({"channel_id":"stream-gamma", "market_type":"MT5"}))
                self.assertEqual(caught.exception.status_code, 429)
                self.assertIn("Adaptive stream capacity reached", str(caught.exception.detail))
            finally:
                for patcher in reversed(patches): patcher.stop()
                for log in temp.glob(".multi_stream_*.log"):
                    log.unlink(missing_ok=True)

if __name__ == "__main__":
    unittest.main()
