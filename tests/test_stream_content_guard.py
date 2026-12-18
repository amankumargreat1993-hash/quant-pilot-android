import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from stream_content_guard import normalize_content_state, market_content_confirmed, gate_decision

class StreamContentGuardTests(unittest.TestCase):
    def test_only_live_market_content_can_retain_signal(self):
        self.assertEqual(gate_decision("REVIEW_SIGNAL", "LIVE_MARKET_CONTENT"), "REVIEW_SIGNAL")
        for state in ("ADVERTISEMENT", "NON_MARKET_CONTENT", "UNKNOWN", None, "garbage"):
            self.assertEqual(gate_decision("REVIEW_SIGNAL", state), "WAIT")

    def test_never_upgrades_or_invents_a_trade_decision(self):
        self.assertEqual(gate_decision("WAIT", "LIVE_MARKET_CONTENT"), "WAIT")
        self.assertEqual(gate_decision("NO_TRADE", "LIVE_MARKET_CONTENT"), "NO_TRADE")
        self.assertEqual(gate_decision("ENTER_NOW", "LIVE_MARKET_CONTENT"), "WAIT")

    def test_unknown_and_unrecognised_content_fail_closed(self):
        self.assertEqual(normalize_content_state(" sponsored "), "UNKNOWN")
        self.assertFalse(market_content_confirmed("ADVERTISEMENT"))
        self.assertFalse(market_content_confirmed(None))

if __name__ == "__main__":
    unittest.main()
