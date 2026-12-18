import asyncio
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
    def _frames(self):
        return [{"captured_at_unix_ms": 1_800_000_000_000, "frame_age_seconds": 1.0}]

    def _field_evidence(self):
        observed = {"symbol": "XAUUSD", "direction": "BUY", "entry": "2000", "stop_loss": "1990", "target": "2020"}
        return {key: {"source": "FRAME", "frame_index": 0, "confidence": 92,
                      "observed_value": value, "evidence": f"visible active chart label/value: {value}"}
                for key, value in observed.items()}

    def test_complete_matching_buy_call_is_review_signal(self):
        result = validate_mt5_review({
            "decision": "REVIEW_SIGNAL", "confidence": 95, "current_call": True,
            "content_state": "LIVE_MARKET_CONTENT",
            "signal": {"symbol": "XAUUSD", "direction": "BUY", "entry": 2000,
                       "stop_loss": 1990, "target": 2020},
            "field_evidence": self._field_evidence(),
        }, "XAUUSD", self._frames())
        self.assertEqual(result["decision"], "REVIEW_SIGNAL")

    def test_advertisement_or_unknown_frame_cannot_authorize_signal(self):
        for state in ("ADVERTISEMENT", "NON_MARKET_CONTENT", "UNKNOWN"):
            result = validate_mt5_review({
                "decision": "REVIEW_SIGNAL", "confidence": 99, "current_call": True,
                "content_state": state,
                "signal": {"symbol": "XAUUSD", "direction": "BUY", "entry": 2000,
                           "stop_loss": 1990, "target": 2020},
            }, "XAUUSD")
            self.assertEqual(result["decision"], "WAIT")
            self.assertEqual(result["content_state"], state)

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
            "field_evidence": self._field_evidence(),
        }, "XAUUSD", self._frames())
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

    def test_confirmed_mt5_entry_creates_mode_specific_execution_alert(self):
        class Request:
            headers = {"x-qp-mt5-token": "test-token"}
            def __init__(self, data): self.data = data
            async def json(self): return self.data

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bridge-alerts.sqlite3"
            with patch.object(mt5_bridge, "DB_PATH", path), patch.object(mt5_bridge, "_check_bridge", lambda request: None):
                mt5_bridge.init_mt5_bridge_db()
                with mt5_bridge._db() as con:
                    con.execute("""INSERT INTO mt5_signal_queue
                        (id,source_session_id,channel_name,presenter_instruction_id,symbol,direction,entry,stop_loss,target,confidence,mode,status,created_at,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("signal-1","session-1","Gold Presenter",None,"XAUUSD","BUY",2000,1990,2020,95,"DEMO","CLAIMED","now","now"))
                response = asyncio.run(mt5_bridge.bridge_result(Request({
                    "signal_id":"signal-1","status":"EXECUTED","ticket":"7001","order_ticket":"8001",
                    "volume":0.1,"fill_price":2001.5,"account_mode":"DEMO",
                    "terminal_server":"ICMarketsSC-Demo", "terminal_login":"12345"
                })))
                self.assertEqual(response["status"], "EXECUTED")
                with mt5_bridge._db() as con:
                    alerts = con.execute("SELECT * FROM qp_execution_alerts").fetchall()
                self.assertEqual(len(alerts), 1)
                self.assertEqual(alerts[0]["mode"], "DEMO")
                self.assertEqual(alerts[0]["event_type"], "ENTRY_FILL")
                self.assertEqual(alerts[0]["broker"], "ICMARKETS_MT5")
                self.assertEqual(alerts[0]["order_id"], "8001")

    def test_mt5_accepted_but_unfilled_order_does_not_trigger_sound(self):
        class Request:
            headers = {"x-qp-mt5-token": "test-token"}
            def __init__(self, data): self.data = data
            async def json(self): return self.data

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bridge-placed-no-fill.sqlite3"
            with patch.object(mt5_bridge, "DB_PATH", path), patch.object(mt5_bridge, "_check_bridge", lambda request: None):
                mt5_bridge.init_mt5_bridge_db()
                with mt5_bridge._db() as con:
                    con.execute("""INSERT INTO mt5_signal_queue
                        (id,source_session_id,channel_name,presenter_instruction_id,symbol,direction,entry,stop_loss,target,confidence,mode,status,created_at,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("signal-placed","session-placed","Gold Presenter",None,"XAUUSD","BUY",2000,1990,2020,95,"LIVE","CLAIMED","now","now"))
                response = asyncio.run(mt5_bridge.bridge_result(Request({
                    "signal_id":"signal-placed","status":"PLACED","order_ticket":"8002",
                    "volume":0,"fill_price":0,"account_mode":"REAL",
                    "terminal_server":"ICMarketsSC-Live", "terminal_login":"12345"
                })))
                self.assertEqual(response["status"], "PLACED")
                with mt5_bridge._db() as con:
                    count = con.execute("SELECT COUNT(*) FROM qp_execution_alerts").fetchone()[0]
                self.assertEqual(count, 0)

    def test_confirmed_mt5_partial_and_full_actions_generate_real_alerts(self):
        class Request:
            headers = {"x-qp-mt5-token": "test-token"}
            def __init__(self, data): self.data = data
            async def json(self): return self.data

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bridge-action-alerts.sqlite3"
            with patch.object(mt5_bridge, "DB_PATH", path), patch.object(mt5_bridge, "_check_bridge", lambda request: None):
                mt5_bridge.init_mt5_bridge_db()
                with mt5_bridge._db() as con:
                    con.execute("""INSERT INTO mt5_position_registry
                        (ticket,source_session_id,channel_name,presenter_instruction_id,symbol,direction,mode,volume,entry_price,stop_loss,target,status,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("7002","session-2","BTC Stream","instruction-2","BTCUSD","BUY","LIVE",0.2,90000,89000,92000,"OPEN","old"))
                    for action_id, action_type, qty in (("action-1","PARTIAL_EXIT",0.1),("action-2","FULL_EXIT",0.1)):
                        con.execute("""INSERT INTO mt5_action_queue
                            (id,source_session_id,presenter_instruction_id,ticket,symbol,action_type,value,quantity,mode,status,created_at,updated_at)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (action_id,"session-2",action_id,"7002","BTCUSD",action_type,0,qty,"LIVE","CLAIMED","now","now"))
                for action_id, closed in (("action-1",0.1),("action-2",0.1)):
                    result = asyncio.run(mt5_bridge.bridge_action_result(Request({
                        "action_id":action_id,"status":"EXECUTED","ticket":"7002","closed_volume":closed,
                        "volume":0,"account_mode":"REAL","terminal_server":"ICMarketsSC-Live"
                    })))
                    self.assertEqual(result["status"], "EXECUTED")
                with mt5_bridge._db() as con:
                    alerts = con.execute("SELECT * FROM qp_execution_alerts ORDER BY id").fetchall()
                self.assertEqual([row["mode"] for row in alerts], ["LIVE","LIVE"])
                self.assertEqual([row["event_type"] for row in alerts], ["PARTIAL_EXIT_FILL","FULL_EXIT_FILL"])

    def test_mt5_automatic_partial_volume_change_and_stop_close_create_alerts(self):
        class Request:
            headers = {"x-qp-mt5-token": "test-token"}
            def __init__(self, data): self.data = data
            async def json(self): return self.data

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bridge-position-alerts.sqlite3"
            with patch.object(mt5_bridge, "DB_PATH", path), patch.object(mt5_bridge, "_check_bridge", lambda request: None):
                mt5_bridge.init_mt5_bridge_db()
                with mt5_bridge._db() as con:
                    con.execute("""INSERT INTO mt5_signal_queue
                        (id,source_session_id,channel_name,presenter_instruction_id,symbol,direction,entry,stop_loss,target,confidence,mode,status,created_at,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("signal-3","session-3","Gold Channel","instruction-3","XAUUSD","BUY",2000,1990,2020,95,"LIVE","EXECUTED","now","now"))
                    con.execute("""INSERT INTO mt5_position_registry
                        (ticket,source_session_id,channel_name,presenter_instruction_id,symbol,direction,mode,volume,entry_price,stop_loss,target,status,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("7003","session-3","Gold Channel","instruction-3","XAUUSD","BUY","LIVE",0.2,2000,1990,2020,"OPEN","old"))
                asyncio.run(mt5_bridge.bridge_position_snapshot(Request({
                    "ticket":"7003","signal_id":"signal-3","symbol":"XAUUSD","direction":"BUY",
                    "volume":0.1,"entry_price":2000,"stop_loss":1990,"target":2020,
                    "current_price":2010,"floating_pnl":1.0,"account_mode":"REAL",
                    "terminal_server":"ICMarketsSC-Live"
                })))
                asyncio.run(mt5_bridge.bridge_position_closed(Request({
                    "ticket":"7003","remaining_volume":0,"exit_price":2020,"current_price":2020,
                    "floating_pnl":2.0,"account_mode":"REAL","terminal_server":"ICMarketsSC-Live"
                })))
                with mt5_bridge._db() as con:
                    alerts = con.execute("SELECT * FROM qp_execution_alerts ORDER BY id").fetchall()
                self.assertEqual([row["event_type"] for row in alerts], ["PARTIAL_EXIT_FILL", "FULL_EXIT_FILL"])
                self.assertEqual([row["mode"] for row in alerts], ["LIVE", "LIVE"])
                self.assertEqual([row["quantity"] for row in alerts], [0.1, 0.1])

    def test_real_release_and_automatic_queue_database_have_expected_columns(self):
        self.assertTrue(mt5_bridge.MT5_REAL_EXECUTION_RELEASED)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(mt5_bridge, "DB_PATH", Path(directory) / "mt5-test.sqlite3"):
                mt5_bridge.init_mt5_bridge_db()
                with mt5_bridge._db() as connection:
                    columns = {row[1] for row in connection.execute("PRAGMA table_info(mt5_signal_queue)")}
                self.assertTrue({"id", "source_session_id", "presenter_instruction_id", "symbol", "direction", "entry", "stop_loss", "target", "mode", "status"}.issubset(columns))


if __name__ == "__main__":
    unittest.main()
