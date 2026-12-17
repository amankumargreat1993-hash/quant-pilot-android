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


class MultiStreamApiTests(unittest.TestCase):
    def test_dashboard_catalog_settings_and_mt5_demo_queue(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            patches = [
                patch.object(main, "DB_PATH", temp / "quant-pilot.sqlite3"),
                patch.object(main, "init_db", lambda: None),
                patch.object(mt5_bridge, "DB_PATH", temp / "mt5.sqlite3"),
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

                    limit = client.post("/api/multi-streams/settings", json={"active_limit": 50})
                    self.assertEqual(limit.status_code, 200)
                    self.assertEqual(limit.json()["active_limit"], 50)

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
                    candidate = {
                        "source_session_id": candidate_session, "channel_name": "Tampered client label",
                        "signal": {"symbol": "FAKE", "direction": "BUY", "entry": 1,
                                   "stop_loss": 0.5, "target": 2},
                        "confidence": 100, "current_call": True,
                    }
                    forged = client.post("/api/mt5/signals", json={
                        **candidate, "source_session_id": "fake-nse-session-0001",
                    })
                    self.assertEqual(forged.status_code, 409)
                    created = client.post("/api/mt5/signals", json=candidate)
                    self.assertEqual(created.status_code, 200)
                    signal_id = created.json()["signal_id"]
                    listed_signal = client.get("/api/mt5/signals").json()["signals"][0]
                    self.assertEqual(listed_signal["symbol"], "XAUUSD")
                    self.assertEqual(listed_signal["channel_name"], "Test MT5 channel")

                    duplicate = client.post("/api/mt5/signals", json=candidate)
                    self.assertEqual(duplicate.status_code, 200)
                    self.assertTrue(duplicate.json()["duplicate"])
                    self.assertEqual(duplicate.json()["signal_id"], signal_id)

                    live = client.post(f"/api/mt5/signals/{signal_id}/approve", json={"mode": "LIVE"})
                    self.assertEqual(live.status_code, 423)
                    demo = client.post(f"/api/mt5/signals/{signal_id}/approve", json={"mode": "DEMO"})
                    self.assertEqual(demo.status_code, 200)
                    self.assertEqual(demo.json()["status"], "APPROVED")

                    bridge_headers = {"X-QP-MT5-Token": "test-mt5-bridge-token"}
                    wrong_broker = client.get("/api/mt5/bridge/next.txt", params={
                        "symbol": "XAUUSD", "account_mode": "DEMO",
                        "terminal_login": "12345", "terminal_server": "OtherBroker-Demo",
                    }, headers=bridge_headers)
                    self.assertEqual(wrong_broker.status_code, 423)
                    self.assertTrue(wrong_broker.text.startswith("LOCKED|"))
                    next_signal = client.get("/api/mt5/bridge/next.txt", params={
                        "symbol": "XAUUSD", "account_mode": "DEMO",
                        "terminal_login": "12345", "terminal_server": "ICMarketsSC-Demo",
                    }, headers=bridge_headers)
                    self.assertEqual(next_signal.status_code, 200)
                    self.assertTrue(next_signal.text.startswith(signal_id + "|XAUUSD|BUY|"))
                    placed = client.post("/api/mt5/bridge/result", headers=bridge_headers, json={
                        "signal_id": signal_id, "status": "PLACED", "ticket": 987654,
                        "volume": 0.01, "fill_price": 0, "retcode": 10008,
                        "message": "Broker accepted, fill not yet confirmed.",
                    })
                    self.assertEqual(placed.status_code, 200)
                    queue_after_placed = client.get("/api/mt5/signals").json()
                    queued_item = next(row for row in queue_after_placed["signals"] if row["id"] == signal_id)
                    self.assertEqual(queued_item["status"], "PLACED")

                    bridge_status = client.get("/api/mt5/status")
                    self.assertEqual(bridge_status.status_code, 200)
                    self.assertFalse(bridge_status.json()["real_execution_released"])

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


if __name__ == "__main__":
    unittest.main()
