import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from presenter_commands import (  # noqa: E402
    make_segment_id,
    validate_presenter_command,
)


class PresenterCommandValidationTests(unittest.TestCase):
    def setUp(self):
        self.transcript = "Buy NIFTY 25000 CE at 120, stop loss 100, target 160 now."
        self.candidate = {
            "command_type": "ENTRY", "command_confidence": 97,
            "explicit": True, "current": True, "ambiguous": False,
            "contradictions": [], "underlying": "NIFTY", "direction": "BUY",
            "option_type": "CE", "strike": 25000, "entry_price": 120,
            "stop_loss": 100, "target": 160,
            "evidence": ["Buy NIFTY 25000 CE at 120"], "model_version": "test-model",
        }
        self.kwargs = dict(session_id="session-123456", source_segment_id="a" * 64,
                           source_timestamp="2026-12-17T04:00:00+00:00",
                           market_type="NSE_OPTIONS", expected_asset="NIFTY")

    def validate(self, candidate=None, transcript=None, **changes):
        args = dict(self.kwargs)
        args.update(changes)
        return validate_presenter_command(candidate or dict(self.candidate),
                                           transcript=transcript or self.transcript, **args)

    def test_valid_buy_ce_entry(self):
        self.assertTrue(self.validate()["valid"])

    def test_valid_buy_pe_entry(self):
        result = self.validate({**self.candidate, "option_type": "PE"})
        self.assertTrue(result["valid"])
        self.assertEqual(result["option_type"], "PE")

    def test_missing_strike_rejected(self):
        candidate = dict(self.candidate); candidate["strike"] = None
        self.assertFalse(self.validate(candidate)["valid"])

    def test_missing_entry_rejected(self):
        candidate = dict(self.candidate); candidate["entry_price"] = None
        self.assertFalse(self.validate(candidate)["valid"])

    def test_missing_stop_rejected(self):
        candidate = dict(self.candidate); candidate["stop_loss"] = None
        self.assertFalse(self.validate(candidate)["valid"])

    def test_missing_target_rejected(self):
        candidate = dict(self.candidate); candidate["target"] = None
        self.assertFalse(self.validate(candidate)["valid"])

    def test_incorrect_price_order_rejected(self):
        candidate = dict(self.candidate); candidate["stop_loss"] = 125
        self.assertFalse(self.validate(candidate)["valid"])

    def test_source_underlying_mismatch_rejected(self):
        self.assertFalse(self.validate(expected_asset="BANKNIFTY")["valid"])

    def test_sell_to_open_rejected(self):
        candidate = dict(self.candidate); candidate["direction"] = "SELL"
        self.assertFalse(self.validate(candidate)["valid"])

    def test_historical_recap_rejected(self):
        text = "Yesterday I said buy NIFTY 25000 CE at 120, stop loss 100, target 160."
        result = self.validate(transcript=text)
        self.assertFalse(result["valid"])

    def test_hypothetical_example_rejected(self):
        text = "For example, suppose buy NIFTY 25000 CE at 120, stop loss 100, target 160."
        self.assertFalse(self.validate(transcript=text)["valid"])

    def test_negated_entry_rejected(self):
        text = "Do not buy NIFTY 25000 CE at 120, stop loss 100, target 160."
        self.assertFalse(self.validate(transcript=text)["valid"])

    def test_commentary_cannot_authorize(self):
        candidate = dict(self.candidate); candidate["command_type"] = "COMMENTARY"
        self.assertFalse(self.validate(candidate)["valid"])

    def test_ambiguous_command_rejected(self):
        candidate = dict(self.candidate); candidate["ambiguous"] = True
        self.assertFalse(self.validate(candidate)["valid"])

    def test_low_confidence_rejected(self):
        candidate = dict(self.candidate); candidate["command_confidence"] = 89
        self.assertFalse(self.validate(candidate)["valid"])

    def test_contradictory_command_rejected(self):
        candidate = dict(self.candidate); candidate["contradictions"] = ["chart is BANKNIFTY"]
        self.assertFalse(self.validate(candidate)["valid"])

    def test_evidence_must_be_traceable_to_transcript(self):
        candidate = dict(self.candidate); candidate["evidence"] = ["unrelated sentence"]
        self.assertFalse(self.validate(candidate)["valid"])

    def test_wrong_session_asset_fails_closed(self):
        self.assertFalse(self.validate(expected_asset="SENSEX")["valid"])

    def test_mt5_buy_geometry(self):
        candidate = {"command_type": "ENTRY", "command_confidence": 97, "explicit": True,
                     "current": True, "ambiguous": False, "contradictions": [],
                     "symbol": "XAUUSD", "direction": "BUY", "entry_price": 2000,
                     "stop_loss": 1990, "target": 2020, "evidence": ["Buy XAUUSD now"]}
        result = validate_presenter_command(candidate, transcript="Buy XAUUSD now at 2000",
            session_id="session-123456", source_segment_id="b"*64,
            source_timestamp="2026-12-17T04:00:00Z", market_type="MT5", expected_asset="XAUUSD")
        self.assertTrue(result["valid"])

    def test_mt5_sell_geometry(self):
        candidate = {"command_type": "ENTRY", "command_confidence": 97, "explicit": True,
                     "current": True, "ambiguous": False, "contradictions": [],
                     "symbol": "BTCUSD", "direction": "SELL", "entry_price": 50000,
                     "stop_loss": 50500, "target": 49000, "evidence": ["Sell BTCUSD now"]}
        result = validate_presenter_command(candidate, transcript="Sell BTCUSD now at 50000",
            session_id="session-123456", source_segment_id="c"*64,
            source_timestamp="2026-12-17T04:00:00Z", market_type="MT5", expected_asset="BTCUSD")
        self.assertTrue(result["valid"])

    def test_mt5_symbol_mismatch(self):
        candidate = {"command_type": "ENTRY", "command_confidence": 97, "explicit": True,
                     "current": True, "ambiguous": False, "contradictions": [],
                     "symbol": "XAUUSD", "direction": "BUY", "entry_price": 2000,
                     "stop_loss": 1990, "target": 2020, "evidence": ["Buy XAUUSD now"]}
        result = validate_presenter_command(candidate, transcript="Buy XAUUSD now at 2000",
            session_id="session-123456", source_segment_id="d"*64,
            source_timestamp="2026-12-17T04:00:00Z", market_type="MT5", expected_asset="BTCUSD")
        self.assertFalse(result["valid"])

    def test_segment_identity_is_deterministic_and_text_bound(self):
        first = make_segment_id("session-123456", 1, 123456789, "Buy NIFTY now")
        same = make_segment_id("session-123456", 1, 123456789, "Buy NIFTY now")
        changed = make_segment_id("session-123456", 1, 123456789, "Sell NIFTY now")
        self.assertEqual(first, same)
        self.assertNotEqual(first, changed)


if __name__ == "__main__":
    unittest.main()
