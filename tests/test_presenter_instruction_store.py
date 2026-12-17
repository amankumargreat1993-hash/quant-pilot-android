import json
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from presenter_instruction_store import (  # noqa: E402
    claim_instruction, get_instruction, init_store, record_instruction,
    recover_interrupted_executions, transition_instruction,
)


class PresenterInstructionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "store.sqlite3"
        init_store(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def command(self, **changes):
        result = {
            "session_id": "session-123456", "source_segment_id": "segment-001",
            "source_timestamp": "2026-12-17T04:00:00Z", "market_type": "NSE_OPTIONS",
            "source_asset": "NIFTY", "command_type": "ENTRY", "command_confidence": 98,
            "fingerprint": "f"*64, "valid": True, "status": "VALIDATED",
            "transcript": "Buy NIFTY 25000 CE at 120 SL 100 target 160",
            "underlying": "NIFTY", "option_type": "CE", "strike": 25000,
            "entry_price": 120, "stop_loss": 100, "target": 160,
        }
        result.update(changes)
        return result

    def test_persists_instruction_payload(self):
        item = record_instruction(self.command(), self.db)["instruction"]
        self.assertEqual(item["status"], "VALIDATED")
        self.assertEqual(json.loads(item["payload_json"])["strike"], 25000)

    def test_same_source_segment_is_duplicate(self):
        first = record_instruction(self.command(), self.db)
        second = record_instruction(self.command(), self.db)
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["instruction"]["id"], second["instruction"]["id"])

    def test_reconnect_replay_across_session_is_suppressed(self):
        first = record_instruction(self.command(), self.db)
        replay = self.command(session_id="session-654321", source_segment_id="different-segment")
        second = record_instruction(replay, self.db)
        self.assertTrue(second["duplicate"])
        self.assertTrue(second["semantic_duplicate"])
        self.assertEqual(first["instruction"]["id"], second["instruction"]["id"])

    def test_different_parameters_form_new_instruction(self):
        record_instruction(self.command(), self.db)
        different = self.command(source_segment_id="segment-002", fingerprint="e"*64, strike=25100)
        self.assertFalse(record_instruction(different, self.db)["duplicate"])

    def test_atomic_claim_only_once(self):
        item = record_instruction(self.command(), self.db)["instruction"]
        self.assertTrue(claim_instruction(item["id"], self.db))
        self.assertFalse(claim_instruction(item["id"], self.db))
        self.assertEqual(get_instruction(item["id"], self.db)["status"], "EXECUTING")

    def test_executed_requires_receipt(self):
        item = record_instruction(self.command(), self.db)["instruction"]
        claim_instruction(item["id"], self.db)
        with self.assertRaises(ValueError):
            transition_instruction(item["id"], "EXECUTED", db_path=self.db)

    def test_execution_receipt_is_audited(self):
        item = record_instruction(self.command(), self.db)["instruction"]
        claim_instruction(item["id"], self.db)
        transition_instruction(item["id"], "EXECUTED", execution_receipt={"trade_id": "trade-1"}, db_path=self.db)
        self.assertEqual(get_instruction(item["id"], self.db)["status"], "EXECUTED")

    def test_restart_recovery_moves_executing_to_waiting_without_retry(self):
        item = record_instruction(self.command(), self.db)["instruction"]
        claim_instruction(item["id"], self.db)
        self.assertEqual(recover_interrupted_executions(self.db), 1)
        self.assertEqual(get_instruction(item["id"], self.db)["status"], "WAITING")
        self.assertFalse(claim_instruction(item["id"], self.db))

    def test_waiting_can_be_cancelled(self):
        item = record_instruction(self.command(status="WAITING", valid=False), self.db)["instruction"]
        transition_instruction(item["id"], "CANCELLED", reason="Cancelled", db_path=self.db, expected_statuses=("WAITING",))
        self.assertEqual(get_instruction(item["id"], self.db)["status"], "CANCELLED")


if __name__ == "__main__":
    unittest.main()
