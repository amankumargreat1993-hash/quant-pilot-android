import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from stream_execution import calculate_quantity, make_signal_key, validate_stream_candidate  # noqa: E402


class StreamExecutionValidationTests(unittest.TestCase):
    def setUp(self):
        self.signal = {
            "underlying": "NIFTY", "direction": "BUY", "option_type": "CE",
            "strike": 25000, "entry": 120, "stop_loss": 100, "target": 160,
        }

    def validate(self, **overrides):
        args = {
            "decision": "REVIEW_SIGNAL", "confidence": 95, "signal": self.signal,
            "selected_underlying": "NIFTY", "source_asset": "NIFTY",
            "missing_fields": [], "contradictions": [],
        }
        args.update(overrides)
        return validate_stream_candidate(**args)

    def test_complete_matching_signal_passes(self):
        self.assertTrue(self.validate()["valid"])

    def test_asset_mismatch_fails_closed(self):
        self.assertFalse(self.validate(source_asset="XAUUSD")["valid"])

    def test_missing_field_fails_closed(self):
        self.assertFalse(self.validate(missing_fields=["target"])["valid"])

    def test_contradiction_fails_closed(self):
        self.assertFalse(self.validate(contradictions=["chart and speaker disagree"])["valid"])

    def test_sell_signal_fails_closed(self):
        signal = dict(self.signal, direction="SELL")
        self.assertFalse(self.validate(signal=signal)["valid"])

    def test_non_order_decision_fails_closed(self):
        self.assertFalse(self.validate(decision="WAIT")["valid"])

    def test_position_sizing_stays_within_risk_limit(self):
        result = calculate_quantity(entry=120, stop_loss=100, lot_size=25,
                                    max_risk=1000, costs=0, requested_lots=3)
        self.assertEqual(result["lots"], 2)
        self.assertEqual(result["quantity"], 50)
        self.assertEqual(result["estimated_risk"], 1000)
        self.assertTrue(result["allowed"])

    def test_one_lot_too_risky_is_blocked(self):
        result = calculate_quantity(entry=200, stop_loss=100, lot_size=25,
                                    max_risk=1000, costs=0, requested_lots=1)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["lots"], 0)

    def test_signal_key_is_deterministic_and_broker_specific(self):
        self.assertEqual(make_signal_key(self.signal, "ZERODHA"), make_signal_key(self.signal, "zerodha"))
        self.assertNotEqual(make_signal_key(self.signal, "ZERODHA"), make_signal_key(self.signal, "ANGELONE"))


if __name__ == "__main__":
    unittest.main()
