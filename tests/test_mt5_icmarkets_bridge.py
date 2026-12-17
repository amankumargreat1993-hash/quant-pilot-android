import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from mt5_stream_review import validate_mt5_review  # noqa: E402
import mt5_bridge  # noqa: E402


class MT5ReviewValidationTests(unittest.TestCase):
    def test_complete_matching_buy_call_is_review_signal(self):
        result = validate_mt5_review({
            "decision": "REVIEW_SIGNAL", "confidence": 95, "current_call": True,
            "signal": {"symbol": "XAUUSD", "direction": "BUY", "entry": 2000,
                       "stop_loss": 1990, "target": 2020},
        }, "XAUUSD")
        self.assertEqual(result["decision"], "REVIEW_SIGNAL")

    def test_symbol_mismatch_fails_closed(self):
        result = validate_mt5_review({
            "decision": "REVIEW_SIGNAL", "confidence": 99, "current_call": True,
            "signal": {"symbol": "BTCUSD", "direction": "BUY", "entry": 100,
                       "stop_loss": 95, "target": 110},
        }, "XAUUSD")
        self.assertEqual(result["decision"], "NO_TRADE")

    def test_invalid_sell_geometry_waits(self):
        result = validate_mt5_review({
            "decision": "REVIEW_SIGNAL", "confidence": 99, "current_call": True,
            "signal": {"symbol": "XAUUSD", "direction": "SELL", "entry": 2000,
                       "stop_loss": 1990, "target": 2010},
        }, "XAUUSD")
        self.assertEqual(result["decision"], "WAIT")
        self.assertIn("price_relationship", result["missing_fields"])

    def test_non_finite_prices_are_rejected(self):
        result = validate_mt5_review({
            "decision": "REVIEW_SIGNAL", "confidence": 99, "current_call": True,
            "signal": {"symbol": "XAUUSD", "direction": "BUY", "entry": 2000,
                       "stop_loss": 1990, "target": float("inf")},
        }, "XAUUSD")
        self.assertEqual(result["decision"], "WAIT")

    def test_no_current_call_never_becomes_review_signal(self):
        result = validate_mt5_review({
            "decision": "REVIEW_SIGNAL", "confidence": 99, "current_call": False,
            "signal": {"symbol": "XAUUSD", "direction": "BUY", "entry": 2000,
                       "stop_loss": 1990, "target": 2020},
        }, "XAUUSD")
        self.assertEqual(result["decision"], "WAIT")

    def test_only_icmarkets_server_names_are_accepted(self):
        self.assertTrue(mt5_bridge.is_icmarkets_server("ICMarketsSC-Demo06"))
        self.assertTrue(mt5_bridge.is_icmarkets_server("icmarketsEU-Demo"))
        self.assertFalse(mt5_bridge.is_icmarkets_server("OtherBroker-Demo"))
        self.assertFalse(mt5_bridge.is_icmarkets_server(""))

    def test_real_release_is_false_and_queue_database_has_expected_columns(self):
        self.assertFalse(mt5_bridge.MT5_REAL_EXECUTION_RELEASED)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(mt5_bridge, "DB_PATH", Path(directory) / "mt5-test.sqlite3"):
                mt5_bridge.init_mt5_bridge_db()
                with mt5_bridge._db() as connection:
                    columns = {row[1] for row in connection.execute("PRAGMA table_info(mt5_signal_queue)")}
                self.assertTrue({"id", "source_session_id", "presenter_instruction_id", "symbol", "direction", "entry", "stop_loss", "target", "mode", "status"}.issubset(columns))


if __name__ == "__main__":
    unittest.main()
