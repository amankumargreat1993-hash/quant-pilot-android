import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
import main  # noqa: E402


class DemoSupervisorTests(unittest.TestCase):
    def test_reconciles_open_zerodha_and_angel_demo_positions_without_dashboard(self):
        trades = [
            {"id": "z1", "broker": "ZERODHA", "token": 111, "symbol": "NIFTYCE"},
            {"id": "a1", "broker": "ANGELONE", "token": 222, "symbol": "BANKNIFTYCE"},
        ]
        with patch.object(main, "all_rows", return_value=trades), \
             patch.object(main, "_fresh_trade_ltp", side_effect=[101.5, 88.0]) as quote, \
             patch.object(main, "evaluate_position") as evaluate:
            result = main.reconcile_demo_positions_once()
        self.assertEqual([x["status"] for x in result], ["RECONCILED", "RECONCILED"])
        self.assertEqual(quote.call_count, 2)
        self.assertEqual(evaluate.call_args_list[0].args, (111, 101.5, "ZERODHA"))
        self.assertEqual(evaluate.call_args_list[1].args, (222, 88.0, "ANGELONE"))

    def test_unavailable_quote_does_not_close_or_mutate_demo_trade(self):
        trades = [{"id": "z1", "broker": "ZERODHA", "token": 111, "symbol": "NIFTYCE"}]
        with patch.object(main, "all_rows", return_value=trades), \
             patch.object(main, "_fresh_trade_ltp", side_effect=RuntimeError("offline")), \
             patch.object(main, "evaluate_position") as evaluate:
            result = main.reconcile_demo_positions_once()
        self.assertEqual(result[0]["status"], "WAITING_FOR_FRESH_QUOTE")
        evaluate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
