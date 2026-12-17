import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from presenter_commands import validate_presenter_instruction


class PresenterInstructionTests(unittest.TestCase):
    def setUp(self):
        self.entry = {
            "event_id": "event-001",
            "transcript": "Buy Nifty 25000 CE at 120, SL 100, target 160.",
            "command_type": "ENTRY",
            "confidence": 98,
            "explicit": True,
            "is_current": True,
            "ambiguous": False,
            "contradictions": [],
            "underlying": "NIFTY",
            "direction": "BUY",
            "option_type": "CE",
            "strike": 25000,
            "entry": 120,
            "stop_loss": 100,
            "target": 160,
        }
        self.position = {
            "id": "trade-1",
            "quantity": 50,
            "lot_size": 25,
            "current_ltp": 125,
            "stop_loss": 100,
        }

    def validate(self, instruction=None, **kwargs):
        return validate_presenter_instruction(
            instruction or self.entry,
            selected_underlying="NIFTY",
            source_asset="NIFTY",
            **kwargs,
        )

    def test_explicit_complete_entry_passes(self):
        self.assertTrue(self.validate()["valid"])

    def test_missing_event_id_fails(self):
        item = dict(self.entry, event_id="")
        self.assertFalse(self.validate(item)["valid"])

    def test_historical_or_hypothetical_statement_fails(self):
        item = dict(self.entry, is_current=False)
        self.assertFalse(self.validate(item)["valid"])

    def test_ambiguous_statement_fails(self):
        item = dict(self.entry, ambiguous=True)
        self.assertFalse(self.validate(item)["valid"])

    def test_conflicting_evidence_fails(self):
        item = dict(self.entry, contradictions=["Chart disagrees"])
        self.assertFalse(self.validate(item)["valid"])

    def test_sell_to_open_fails(self):
        item = dict(self.entry, direction="SELL")
        self.assertFalse(self.validate(item)["valid"])

    def test_invalid_price_order_fails(self):
        item = dict(self.entry, stop_loss=130)
        self.assertFalse(self.validate(item)["valid"])

    def test_wrong_asset_fails(self):
        item = dict(self.entry, underlying="BANKNIFTY")
        self.assertFalse(self.validate(item)["valid"])

    def test_sl_modification_requires_matching_open_trade(self):
        item = dict(
            self.entry,
            command_type="MODIFY_SL",
            target_trade_id="trade-1",
            new_price=110,
        )
        self.assertTrue(self.validate(item, open_positions=[self.position])["valid"])
        self.assertFalse(self.validate(item)["valid"])

    def test_sl_tightening_passes(self):
        item = dict(
            self.entry,
            command_type="MODIFY_SL",
            target_trade_id="trade-1",
            new_price=110,
        )
        self.assertTrue(self.validate(item, open_positions=[self.position])["valid"])

    def test_sl_loosening_fails(self):
        item = dict(
            self.entry,
            command_type="MODIFY_SL",
            target_trade_id="trade-1",
            new_price=90,
        )
        result = self.validate(item, open_positions=[self.position])
        self.assertFalse(result["valid"])

    def test_sl_change_without_existing_sl_fails(self):
        item = dict(
            self.entry,
            command_type="MODIFY_SL",
            target_trade_id="trade-1",
            new_price=110,
        )
        position = dict(self.position)
        position.pop("stop_loss")
        result = self.validate(item, open_positions=[position])
        self.assertFalse(result["valid"])

    def test_invalid_sl_above_current_price_fails(self):
        item = dict(
            self.entry,
            command_type="MODIFY_SL",
            target_trade_id="trade-1",
            new_price=130,
        )
        self.assertFalse(self.validate(item, open_positions=[self.position])["valid"])

    def test_target_modification(self):
        item = dict(
            self.entry,
            command_type="MODIFY_TARGET",
            target_trade_id="trade-1",
            new_price=150,
        )
        self.assertTrue(self.validate(item, open_positions=[self.position])["valid"])

    def test_partial_exit_whole_lot(self):
        item = dict(
            self.entry,
            command_type="PARTIAL_EXIT",
            target_trade_id="trade-1",
            quantity=25,
        )
        self.assertTrue(self.validate(item, open_positions=[self.position])["valid"])

    def test_partial_exit_invalid_quantity_fails(self):
        item = dict(
            self.entry,
            command_type="PARTIAL_EXIT",
            target_trade_id="trade-1",
            quantity=10,
        )
        self.assertFalse(self.validate(item, open_positions=[self.position])["valid"])

    def test_full_exit_requires_matching_position(self):
        item = dict(self.entry, command_type="FULL_EXIT", target_trade_id="trade-1")
        self.assertTrue(self.validate(item, open_positions=[self.position])["valid"])
        self.assertFalse(self.validate(item)["valid"])

    def test_cancel_requires_known_pending_instruction(self):
        item = dict(
            self.entry,
            command_type="CANCEL",
            target_instruction_id="pending-1",
        )
        self.assertTrue(
            self.validate(item, open_instruction_ids=["pending-1"])["valid"]
        )
        self.assertFalse(self.validate(item)["valid"])

    def test_commentary_never_executes(self):
        item = dict(self.entry, command_type="COMMENTARY")
        self.assertFalse(self.validate(item)["valid"])


if __name__ == "__main__":
    unittest.main()
