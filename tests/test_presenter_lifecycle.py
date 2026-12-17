import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from sqlite_test_utils import managed_sqlite  # noqa: E402

from presenter_instruction_store import claim_instruction, init_store, record_instruction, get_instruction  # noqa: E402
from presenter_lifecycle import apply_nse_lifecycle_action  # noqa: E402




class PresenterLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "trades.sqlite3"
        init_store(self.db)
        with managed_sqlite(self.db) as con:
            con.executescript("""
            CREATE TABLE trades (
                id TEXT PRIMARY KEY, status TEXT NOT NULL, underlying TEXT NOT NULL,
                symbol TEXT NOT NULL, expiry TEXT NOT NULL, strike REAL NOT NULL,
                option_type TEXT NOT NULL, token INTEGER, quantity INTEGER NOT NULL,
                entry REAL NOT NULL, stop_loss REAL NOT NULL, target REAL NOT NULL,
                costs REAL NOT NULL DEFAULT 0, current_ltp REAL, exit REAL,
                pnl REAL, exit_reason TEXT, source TEXT NOT NULL, reason TEXT,
                opened_at TEXT NOT NULL, closed_at TEXT, broker TEXT NOT NULL DEFAULT 'ZERODHA',
                lot_size INTEGER, original_quantity INTEGER, realised_pnl REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE trade_lifecycle_events (
                id TEXT PRIMARY KEY, trade_id TEXT NOT NULL, instruction_id TEXT,
                event_type TEXT NOT NULL, old_values_json TEXT, new_values_json TEXT, created_at TEXT NOT NULL
            );
            CREATE TABLE trade_exit_fills (
                id TEXT PRIMARY KEY, trade_id TEXT NOT NULL, instruction_id TEXT,
                quantity INTEGER NOT NULL, exit_price REAL NOT NULL, costs_allocated REAL NOT NULL,
                realised_pnl REAL NOT NULL, created_at TEXT NOT NULL
            );
            """)
        self.insert_trade()

    def tearDown(self):
        self.temp.cleanup()

    def insert_trade(self, *, lot_size=25, quantity=50, costs=50):
        with managed_sqlite(self.db) as con:
            con.execute("""INSERT INTO trades
                (id,status,underlying,symbol,expiry,strike,option_type,token,quantity,entry,stop_loss,target,
                 costs,current_ltp,source,reason,opened_at,broker,lot_size,original_quantity,realised_pnl)
                VALUES('trade-1','OPEN','NIFTY','NIFTY26DEC25000CE','2026-12-31',25000,'CE',123,?,100,80,150,?,100,'TEST','', '2026-12-17T00:00:00Z','ZERODHA',?,?,0)""",
                (quantity, costs, lot_size, quantity))

    def create_action(self, action, **fields):
        payload = {"valid": True, "status": "VALIDATED", "command_type": action,
                   "underlying": "NIFTY", "target_trade_id": "trade-1", **fields}
        command = {"session_id": "session-123456", "source_segment_id": f"segment-{action}-{fields.get('sequence', 1)}",
                   "source_timestamp": "2026-12-17T04:00:00Z", "market_type": "NSE_OPTIONS",
                   "source_asset": "NIFTY", "command_type": action, "command_confidence": 98,
                   "fingerprint": (action + str(fields)).encode().hex()[:64].ljust(64, "0"),
                   "status": "VALIDATED", "valid": True, "transcript": "validated presenter instruction", **payload}
        row = record_instruction(command, self.db)["instruction"]
        self.assertTrue(claim_instruction(row["id"], self.db))
        return row["id"]

    def fetch_trade(self):
        with managed_sqlite(self.db) as con:
            con.row_factory = sqlite3.Row
            return dict(con.execute("SELECT * FROM trades WHERE id='trade-1'").fetchone())

    def test_stop_loss_tightening(self):
        iid = self.create_action("MODIFY_SL", stop_loss=110)
        result = apply_nse_lifecycle_action(self.db, iid, current_price=120)
        self.assertTrue(result["executed"])
        self.assertEqual(self.fetch_trade()["stop_loss"], 110)
        self.assertEqual(get_instruction(iid, self.db)["status"], "EXECUTED")

    def test_stop_loss_loosening_rejected(self):
        iid = self.create_action("MODIFY_SL", stop_loss=70)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)
        self.assertEqual(self.fetch_trade()["stop_loss"], 80)
        self.assertEqual(get_instruction(iid, self.db)["status"], "EXECUTING")

    def test_stop_loss_at_or_above_ltp_rejected(self):
        iid = self.create_action("MODIFY_SL", stop_loss=120)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_stop_loss_above_target_rejected(self):
        iid = self.create_action("MODIFY_SL", stop_loss=151)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=140)

    def test_target_modification(self):
        iid = self.create_action("MODIFY_TARGET", target=180)
        result = apply_nse_lifecycle_action(self.db, iid, current_price=120)
        self.assertEqual(result["new_target"], 180)
        self.assertEqual(self.fetch_trade()["target"], 180)

    def test_target_below_market_rejected(self):
        iid = self.create_action("MODIFY_TARGET", target=110)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_target_same_value_rejected(self):
        iid = self.create_action("MODIFY_TARGET", target=150)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_partial_exit_records_net_realised_profit(self):
        iid = self.create_action("PARTIAL_EXIT", quantity=25)
        result = apply_nse_lifecycle_action(self.db, iid, current_price=120)
        trade = self.fetch_trade()
        self.assertEqual(trade["quantity"], 25)
        self.assertEqual(trade["costs"], 25)
        self.assertEqual(trade["realised_pnl"], 475)
        self.assertEqual(result["realised_pnl"], 475)
        with managed_sqlite(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trade_exit_fills").fetchone()[0], 1)

    def test_partial_exit_requires_whole_lot(self):
        iid = self.create_action("PARTIAL_EXIT", quantity=10)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_partial_exit_must_leave_open_quantity(self):
        iid = self.create_action("PARTIAL_EXIT", quantity=50)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_partial_exit_legacy_lot_size_unknown_fails_closed(self):
        with managed_sqlite(self.db) as con:
            con.execute("UPDATE trades SET lot_size=NULL WHERE id='trade-1'")
        iid = self.create_action("PARTIAL_EXIT", quantity=25)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_full_exit_realises_remaining_and_prior_partial_profit(self):
        first = self.create_action("PARTIAL_EXIT", quantity=25, sequence=1)
        apply_nse_lifecycle_action(self.db, first, current_price=120)
        second = self.create_action("FULL_EXIT", sequence=2)
        result = apply_nse_lifecycle_action(self.db, second, current_price=130)
        trade = self.fetch_trade()
        self.assertEqual(trade["status"], "CLOSED")
        self.assertEqual(trade["pnl"], 1200)
        self.assertEqual(result["realised_pnl"], 1200)
        with managed_sqlite(self.db) as con:
            self.assertEqual(con.execute("SELECT SUM(quantity) FROM trade_exit_fills").fetchone()[0], 50)

    def test_full_exit_legacy_trade_without_lot_metadata(self):
        with managed_sqlite(self.db) as con:
            con.execute("UPDATE trades SET lot_size=NULL WHERE id='trade-1'")
        iid = self.create_action("FULL_EXIT", sequence=8)
        result = apply_nse_lifecycle_action(self.db, iid, current_price=105)
        self.assertEqual(result["remaining_quantity"], 0)
        self.assertEqual(self.fetch_trade()["status"], "CLOSED")

    def test_wrong_underlying_trade_rejected(self):
        with managed_sqlite(self.db) as con:
            con.execute("UPDATE trades SET underlying='BANKNIFTY' WHERE id='trade-1'")
        iid = self.create_action("FULL_EXIT")
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_unknown_trade_rejected(self):
        iid = self.create_action("FULL_EXIT", target_trade_id="trade-missing")
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)

    def test_missing_quote_rejected(self):
        iid = self.create_action("FULL_EXIT")
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=None)

    def test_cancellation_only_targets_same_session_pending_instruction(self):
        pending_command = {"session_id": "session-123456", "source_segment_id": "pending-segment",
            "source_timestamp": "2026-12-17T03:59:00Z", "market_type": "NSE_OPTIONS", "source_asset": "NIFTY",
            "command_type": "ENTRY", "command_confidence": 97, "fingerprint": "1"*64,
            "status": "VALIDATED", "valid": True, "transcript": "pending entry",
            "underlying": "NIFTY", "option_type": "CE", "strike": 25000, "entry_price": 120,
            "stop_loss": 100, "target": 160}
        pending = record_instruction(pending_command, self.db)["instruction"]
        cancel_id = self.create_action("CANCEL", pending_instruction_id=pending["id"], sequence=3)
        result = apply_nse_lifecycle_action(self.db, cancel_id, current_price=None)
        self.assertEqual(result["cancelled_instruction_id"], pending["id"])
        self.assertEqual(get_instruction(pending["id"], self.db)["status"], "CANCELLED")
        self.assertEqual(get_instruction(cancel_id, self.db)["status"], "EXECUTED")

    def test_cancel_unknown_id_rejected(self):
        iid = self.create_action("CANCEL", pending_instruction_id="missing-pending", sequence=5)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, iid, current_price=None)

    def test_cancel_cannot_cancel_instruction_from_another_session(self):
        pending_command = {"session_id": "other-session-123", "source_segment_id": "other-pending",
            "source_timestamp": "2026-12-17T03:59:00Z", "market_type": "NSE_OPTIONS", "source_asset": "NIFTY",
            "command_type": "ENTRY", "command_confidence": 97, "fingerprint": "2"*64,
            "status": "VALIDATED", "valid": True, "transcript": "pending entry"}
        pending = record_instruction(pending_command, self.db)["instruction"]
        cancel_id = self.create_action("CANCEL", pending_instruction_id=pending["id"], sequence=6)
        with self.assertRaises(ValueError):
            apply_nse_lifecycle_action(self.db, cancel_id, current_price=None)

    def test_sql_transaction_rolls_back_trade_and_instruction(self):
        iid = self.create_action("MODIFY_SL", stop_loss=110)
        with managed_sqlite(self.db) as con:
            con.execute("""CREATE TRIGGER force_trade_update_failure BEFORE UPDATE OF stop_loss ON trades
                           BEGIN SELECT RAISE(ABORT, 'forced rollback'); END;""")
        with self.assertRaises(sqlite3.DatabaseError):
            apply_nse_lifecycle_action(self.db, iid, current_price=120)
        self.assertEqual(self.fetch_trade()["stop_loss"], 80)
        self.assertEqual(get_instruction(iid, self.db)["status"], "EXECUTING")
        with managed_sqlite(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM trade_lifecycle_events").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
