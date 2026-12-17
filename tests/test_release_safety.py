import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from sqlite_test_utils import managed_sqlite  # noqa: E402

import main  # noqa: E402
from pydantic import ValidationError  # noqa: E402




class ReleaseSafetyTests(unittest.TestCase):
    def test_real_release_constant_overrides_env_opt_in(self):
        with patch.dict(os.environ, {"LIVE_ORDERS_ENABLED": "1", "AUTO_EXECUTE": "1"}):
            self.assertFalse(main.REAL_EXECUTION_RELEASED)
            self.assertFalse(main.live_orders_enabled())

    def test_real_order_submission_fails_before_broker_access(self):
        with patch.dict(os.environ, {"LIVE_ORDERS_ENABLED": "1"}):
            with self.assertRaises(main.HTTPException) as caught:
                main.submit_option_buy("ZERODHA", "NIFTYTEST", 1, 25, 100, 90)
        self.assertEqual(caught.exception.status_code, 423)

    def test_health_identifies_direct_ingest_and_remote_phone_role(self):
        health = main.health()
        self.assertEqual(health["version"], "5.7.0")
        self.assertEqual(health["screen_capture"], "disabled-direct-stream-ingest-only")
        self.assertEqual(health["phone_role"], "remote_dashboard_controller")
        self.assertEqual(health["ingest_mode"], "youtube_yt_dlp_ffmpeg")
        self.assertFalse(health["live_orders_enabled"])

    def test_execution_settings_reject_live_mode(self):
        with self.assertRaises(ValidationError):
            main.ExecutionSettingsBody(mode="LIVE", broker="ZERODHA")
        body = main.ExecutionSettingsBody(mode="DEMO", broker="ZERODHA")
        self.assertEqual(body.mode, "DEMO")

    def test_entry_trade_receipt_can_be_recovered_after_process_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "trades.sqlite3"
            with managed_sqlite(path) as con:
                con.execute("""CREATE TABLE trades(
                    id TEXT,status TEXT,broker TEXT,symbol TEXT,quantity INTEGER,
                    entry REAL,reason TEXT,opened_at TEXT)""")
                con.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)", (
                    "trade-1", "OPEN", "ZERODHA", "NIFTYTEST", 25, 120.0,
                    "PRESENTER_INSTRUCTION:abc123 · test", "2026-12-17T00:00:00Z"))
            receipt = main.presenter_trade_receipt("abc123", path)
            self.assertEqual(receipt["trade_id"], "trade-1")
            self.assertTrue(receipt["recovered"])
            self.assertEqual(receipt["trade_status"], "OPEN")

    def test_closed_entry_trade_is_still_recoverable_to_prevent_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "trades.sqlite3"
            with managed_sqlite(path) as con:
                con.execute("""CREATE TABLE trades(
                    id TEXT,status TEXT,broker TEXT,symbol TEXT,quantity INTEGER,
                    entry REAL,reason TEXT,opened_at TEXT)""")
                con.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)", (
                    "trade-closed", "CLOSED", "ANGELONE", "NIFTYTEST", 25, 120.0,
                    "PRESENTER_INSTRUCTION:closed-abc", "2026-12-17T00:00:00Z"))
            receipt = main.presenter_trade_receipt("closed-abc", path)
            self.assertEqual(receipt["trade_status"], "CLOSED")


if __name__ == "__main__":
    unittest.main()
