import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from presenter_instruction_store import (
    init_instruction_store,
    receive_instruction,
    update_instruction_status,
    get_instruction,
)


class PresenterInstructionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "test.sqlite3"
        init_instruction_store(self.db_path)
        self.instruction = {
            "event_id": "presenter-event-001",
            "transcript": "Buy Nifty 25000 CE at 120.",
            "command_type": "ENTRY",
            "confidence": 98,
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_new_instruction_is_received(self):
        result = receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        self.assertTrue(result["accepted"])
        self.assertFalse(result["duplicate"])
        self.assertEqual(result["status"], "RECEIVED")

    def test_duplicate_event_rejected_across_sessions(self):
        first = receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        second = receive_instruction(
            self.db_path, "session-002", self.instruction
        )
        self.assertTrue(first["accepted"])
        self.assertFalse(second["accepted"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(second["original_session_id"], "session-001")

    def test_original_record_is_not_overwritten_by_duplicate(self):
        receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        changed = dict(
            self.instruction,
            transcript="A different instruction",
        )
        receive_instruction(self.db_path, "session-002", changed)

        saved = get_instruction(
            self.db_path, "presenter-event-001"
        )
        self.assertEqual(
            saved["transcript"],
            "Buy Nifty 25000 CE at 120.",
        )
        self.assertEqual(saved["session_id"], "session-001")

    def test_status_transition(self):
        receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        result = update_instruction_status(
            self.db_path,
            "presenter-event-001",
            "VALIDATED",
        )
        self.assertEqual(result["status"], "VALIDATED")

    def test_invalid_status_transition_rejected(self):
        receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        with self.assertRaises(ValueError):
            update_instruction_status(
                self.db_path,
                "presenter-event-001",
                "EXECUTED",
            )

    def test_executed_record_is_terminal(self):
        receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        update_instruction_status(
            self.db_path, "presenter-event-001", "VALIDATED"
        )
        update_instruction_status(
            self.db_path, "presenter-event-001", "EXECUTED"
        )
        with self.assertRaises(ValueError):
            update_instruction_status(
                self.db_path, "presenter-event-001", "RECEIVED"
            )

    def test_rejected_record_is_terminal(self):
        receive_instruction(
            self.db_path, "session-001", self.instruction
        )
        update_instruction_status(
            self.db_path, "presenter-event-001", "REJECTED"
        )
        with self.assertRaises(ValueError):
            update_instruction_status(
                self.db_path, "presenter-event-001", "VALIDATED"
            )

    def test_missing_event_id_rejected(self):
        bad = dict(self.instruction, event_id="")
        with self.assertRaises(ValueError):
            receive_instruction(self.db_path, "session-001", bad)

    def test_missing_transcript_rejected(self):
        bad = dict(self.instruction, transcript="")
        with self.assertRaises(ValueError):
            receive_instruction(self.db_path, "session-001", bad)

    def test_unknown_event_status_update_rejected(self):
        with self.assertRaises(KeyError):
            update_instruction_status(
                self.db_path, "does-not-exist", "VALIDATED"
            )


if __name__ == "__main__":
    unittest.main()
