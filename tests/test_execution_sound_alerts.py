import sqlite3
import tempfile
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from execution_alerts import ensure_execution_alerts, record_execution_alert, read_execution_alerts  # noqa: E402


class ExecutionSoundAlertStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "alerts.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def test_demo_and_live_fill_alerts_keep_modes_separate(self):
        con = sqlite3.connect(self.db)
        try:
            ensure_execution_alerts(con)
            self.assertTrue(record_execution_alert(
                con, event_key="paper:1:entry", mode="DEMO", broker="ZERODHA",
                event_type="ENTRY_FILL", channel_name="Index Signals", symbol="NIFTY26CE",
                quantity=50, fill_price=100.25, order_id="PAPER-1", position_ref="1", source="PAPER",
            ))
            self.assertTrue(record_execution_alert(
                con, event_key="broker:LIVE:ANGELONE:OR-99:25", mode="LIVE", broker="ANGELONE",
                event_type="ENTRY_FILL", channel_name="Option Desk", symbol="BANKNIFTY26PE",
                quantity=25, fill_price=212.5, order_id="OR-99", position_ref="pos-99", source="BROKER",
            ))
            self.assertFalse(record_execution_alert(
                con, event_key="paper:1:entry", mode="DEMO", broker="ZERODHA",
                event_type="ENTRY_FILL", symbol="NIFTY26CE", quantity=50,
            ))
            con.commit()
        finally:
            con.close()
        alerts = read_execution_alerts(self.db)["alerts"]
        self.assertEqual([a["mode"] for a in alerts], ["DEMO", "LIVE"])
        self.assertEqual(alerts[0]["fill_price"], 100.25)
        self.assertEqual(alerts[1]["broker"], "ANGELONE")

    def test_bootstrap_skips_historical_alerts_and_cursor_reads_new_fills(self):
        con = sqlite3.connect(self.db)
        try:
            ensure_execution_alerts(con)
            record_execution_alert(con, event_key="old", mode="DEMO", broker="PAPER", event_type="ENTRY_FILL")
            con.commit()
        finally:
            con.close()
        snapshot = read_execution_alerts(self.db, bootstrap=True)
        self.assertEqual(snapshot["alerts"], [])
        self.assertEqual(snapshot["latest_id"], 1)
        con = sqlite3.connect(self.db)
        try:
            record_execution_alert(con, event_key="new", mode="LIVE", broker="ZERODHA", event_type="FULL_EXIT_FILL")
            con.commit()
        finally:
            con.close()
        later = read_execution_alerts(self.db, after_id=snapshot["latest_id"])
        self.assertEqual(len(later["alerts"]), 1)
        self.assertEqual(later["alerts"][0]["event_type"], "FULL_EXIT_FILL")

    def test_only_demo_or_live_modes_are_accepted(self):
        con = sqlite3.connect(self.db)
        try:
            with self.assertRaises(ValueError):
                record_execution_alert(con, event_key="bad", mode="PAPER", broker="PAPER", event_type="ENTRY_FILL")
        finally:
            con.close()


class PaperExecutionSoundAlertTests(unittest.TestCase):
    def test_demo_entry_and_automatic_target_exit_emit_fill_alerts(self):
        import main
        from unittest.mock import patch
        from execution_alerts import read_execution_alerts
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paper.sqlite3"
            with patch.object(main, "DB_PATH", path):
                main.init_db()
                body = main.OpenPaperBody(
                    underlying="NIFTY", symbol="NIFTYTEST", expiry="2026-12-24",
                    strike=25000, option_type="CE", token=123456, lot_size=1,
                    quantity=1, broker="DEMO", stop_loss=90, target=120,
                    manual_ltp=100, reason="CHANNEL:Test Live Channel · simulated fill",
                )
                opened = main.open_paper(body)
                self.assertTrue(opened["opened"])
                main.evaluate_position(123456, 121.0, "DEMO")
                alerts = read_execution_alerts(path)["alerts"]
                self.assertEqual([a["mode"] for a in alerts], ["DEMO", "DEMO"])
                self.assertEqual([a["event_type"] for a in alerts], ["ENTRY_FILL", "FULL_EXIT_FILL"])
                self.assertTrue(all(a["channel_name"] == "Test Live Channel" for a in alerts))


class ExecutionSoundDashboardSourceTests(unittest.TestCase):
    def test_dashboard_uses_different_demo_and_real_sound_signatures(self):
        js = (ROOT / "backend" / "static" / "execution-sounds.js").read_text(encoding="utf-8")
        html = (ROOT / "backend" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("playDemoSound", js)
        self.assertIn("playRealSound", js)
        self.assertIn("tone(784", js)
        self.assertIn("tone(392", js)
        self.assertIn("/api/execution/alerts", js)
        self.assertIn("bootstrap=true", js)
        self.assertIn("localStorage.getItem(ENABLE_KEY); } catch", js)
        self.assertIn("Number(data.latest_id) < cursor", js)
        self.assertIn("execution-sounds.js", html)
        self.assertIn("executionSoundButton", html)


if __name__ == "__main__":
    unittest.main()
