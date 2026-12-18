import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from broker_auto_execution import BrokerAutoExecution, EntryRequest  # noqa: E402
from execution_alerts import read_execution_alerts  # noqa: E402


class FakeOrderAdapter:
    broker = "ZERODHA"

    def __init__(self):
        self.orders = {}
        self.counter = 0
        self.quote = 100.0
        self.raise_after_accept = False
        self.raise_after_exit_accept = False
        self.fail_find_tag_once = False
        self.fail_exit_find_once = False
        self.fail_exit_lookup_after_accept = False
        self.fail_cancel_order_once = ""
        self.cancel_fail_remaining = 0

    def _id(self, prefix):
        self.counter += 1
        return f"{prefix}-{self.counter}"

    def place_entry(self, *, symbol, token, quantity, tag):
        order_id = self._id("entry")
        self.orders[order_id] = {"status":"COMPLETE","filled_quantity":quantity,"average_price":100.0,"tag":tag}
        if self.raise_after_accept:
            self.raise_after_accept = False
            raise TimeoutError("simulated response lost after broker acceptance")
        return order_id

    def place_stop(self, *, symbol, token, quantity, stop, tag, tick_size=0.05):
        order_id = self._id("stop")
        self.orders[order_id] = {"status":"TRIGGER PENDING","filled_quantity":0,"average_price":0,"quantity":quantity,"stop":stop,"tag":tag}
        return order_id

    def place_exit(self, *, symbol, token, quantity, tag):
        order_id = self._id("exit")
        self.orders[order_id] = {"status":"COMPLETE","filled_quantity":quantity,"average_price":self.quote,"tag":tag}
        if self.raise_after_exit_accept:
            self.raise_after_exit_accept = False
            if self.fail_exit_lookup_after_accept:
                self.fail_exit_find_once = True
                self.fail_exit_lookup_after_accept = False
            raise TimeoutError("simulated exit response lost after broker acceptance")
        return order_id

    def modify_stop(self, *, order_id, symbol, token, quantity, stop, tick_size=0.05):
        self.orders[order_id]["stop"] = stop
        self.orders[order_id]["quantity"] = quantity
        return order_id

    def cancel_order(self, *, order_id, variety):
        if self.fail_cancel_order_once == order_id and self.cancel_fail_remaining > 0:
            self.cancel_fail_remaining -= 1
            if self.cancel_fail_remaining <= 0:
                self.fail_cancel_order_once = ""
            raise TimeoutError("simulated cancellation response loss")
        self.orders[order_id]["status"] = "CANCELLED"
        return order_id

    def order_info(self, order_id):
        if order_id not in self.orders:
            raise RuntimeError("missing fake order")
        return dict(self.orders[order_id])

    def find_order_by_tag(self, tag):
        if self.fail_find_tag_once:
            self.fail_find_tag_once = False
            raise TimeoutError("simulated order-book lookup outage")
        if self.fail_exit_find_once and str(tag).startswith("QPX"):
            self.fail_exit_find_once = False
            raise TimeoutError("simulated exit order-book lookup outage")
        for order_id, data in self.orders.items():
            if data.get("tag") == tag:
                return order_id
        return ""

    def ltp(self, *, symbol, token):
        return self.quote


class BrokerAutoExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "auto.sqlite3"
        self.engine = BrokerAutoExecution(self.db)
        self.adapter = FakeOrderAdapter()

    def tearDown(self):
        self.temp.cleanup()

    def request(self, instruction="presenter-001"):
        return EntryRequest(
            instruction_id=instruction, session_id="stream-session-001",
            channel_name="Test presenter channel", channel_url="https://youtube.com/@test/live",
            mode="LIVE", broker="ZERODHA", underlying="NIFTY", symbol="NIFTYTEST",
            token=12345, expiry="2026-12-24", strike=25000, option_type="CE",
            lot_size=1, quantity=4, entry_reference=100, stop_loss=90, target=140,
            max_risk=1000, estimated_costs=0,
        )

    def test_entry_fill_is_confirmed_before_protective_stop_and_open_state(self):
        result = self.engine.open_position(self.request(), self.adapter)
        position = result["position"]
        self.assertEqual(position["status"], "OPEN")
        self.assertEqual(position["quantity"], 4)
        self.assertTrue(position["entry_order_id"])
        self.assertTrue(position["stop_order_id"])
        self.assertEqual(self.adapter.orders[position["stop_order_id"]]["quantity"], 4)
        events = [x["event_type"] for x in self.engine.list_positions()[0]["events"]]
        self.assertIn("POSITION_PROTECTED", events)

    def test_confirmed_live_entry_and_lifecycle_fills_create_distinct_alerts(self):
        opened = self.engine.open_position(self.request("presenter-audio-fill"), self.adapter)
        position = opened["position"]
        initial = read_execution_alerts(self.db, bootstrap=True)
        alerts = read_execution_alerts(self.db, after_id=0)["alerts"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["mode"], "LIVE")
        self.assertEqual(alerts[0]["event_type"], "ENTRY_FILL")
        self.assertEqual(alerts[0]["broker"], "ZERODHA")
        self.assertEqual(alerts[0]["channel_name"], "Test presenter channel")
        self.assertEqual(alerts[0]["order_id"], position["entry_order_id"])

        # Reconciliation of the same OPEN position does not replay the entry alert.
        self.engine.reconcile_position(position["id"], self.adapter)
        self.assertEqual(len(read_execution_alerts(self.db, after_id=0)["alerts"]), 1)

        self.adapter.quote = 115.0
        self.engine.reconcile_position(position["id"], self.adapter)
        self.adapter.quote = 140.0
        self.engine.reconcile_position(position["id"], self.adapter)
        later = read_execution_alerts(self.db, after_id=1)["alerts"]
        self.assertEqual([x["event_type"] for x in later], ["PARTIAL_EXIT_FILL", "FULL_EXIT_FILL"])
        self.assertTrue(all(x["mode"] == "LIVE" for x in later))

    def test_order_submission_without_fill_does_not_create_sound_alert(self):
        class PendingEntry(FakeOrderAdapter):
            def place_entry(self, *, symbol, token, quantity, tag):
                order_id = self._id("entry")
                self.orders[order_id] = {"status":"OPEN","filled_quantity":0,"average_price":0,"tag":tag}
                return order_id
        adapter = PendingEntry()
        result = self.engine.open_position(self.request("presenter-pending-no-sound"), adapter)
        self.assertEqual(result["position"]["status"], "ENTRY_PENDING")
        self.assertEqual(read_execution_alerts(self.db)["alerts"], [])

    def test_same_presenter_instruction_never_sends_a_duplicate_entry(self):
        first = self.engine.open_position(self.request(), self.adapter)
        count = len([x for x in self.adapter.orders if x.startswith("entry-")])
        second = self.engine.open_position(self.request(), self.adapter)
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["position"]["id"], second["position"]["id"])
        self.assertEqual(count, 1)

    def test_lost_entry_response_recovers_by_tag_instead_of_resubmitting(self):
        self.adapter.raise_after_accept = True
        result = self.engine.open_position(self.request("presenter-002"), self.adapter)
        self.assertEqual(result["position"]["status"], "OPEN")
        self.assertEqual(len([x for x in self.adapter.orders if x.startswith("entry-")]), 1)

    def test_automatic_partial_trail_and_target_full_exit(self):
        opened = self.engine.open_position(self.request("presenter-003"), self.adapter)
        pid = opened["position"]["id"]
        self.adapter.quote = 115.0  # +1.5R: automatically book two of four units.
        partial = self.engine.reconcile_position(pid, self.adapter)["position"]
        self.assertEqual(partial["status"], "OPEN")
        self.assertEqual(partial["quantity"], 2)
        self.assertEqual(partial["partial_exit_done"], 1)
        self.adapter.quote = 120.0  # +2R: stop moves to +0.5R.
        trailed = self.engine.reconcile_position(pid, self.adapter)["position"]
        self.assertGreaterEqual(float(trailed["stop_loss"]), 105.0)
        self.adapter.quote = 140.0  # target: remaining quantity fully exited.
        closed = self.engine.reconcile_position(pid, self.adapter)["position"]
        self.assertEqual(closed["status"], "CLOSED")
        self.assertEqual(closed["quantity"], 0)
        events = [x["event_type"] for x in self.engine.list_positions()[0]["events"]]
        self.assertIn("PARTIAL_EXIT", events)
        self.assertIn("FULL_EXIT", events)

    def test_rejected_protective_stop_is_recreated_before_position_management(self):
        opened = self.engine.open_position(self.request("presenter-stop-recovery"), self.adapter)
        pid = opened["position"]["id"]
        old_stop = opened["position"]["stop_order_id"]
        self.adapter.orders[old_stop]["status"] = "REJECTED"
        self.adapter.quote = 101.0
        result = self.engine.reconcile_position(pid, self.adapter)
        self.assertEqual(result["position"]["status"], "OPEN")
        new_stop = result["position"]["stop_order_id"]
        self.assertNotEqual(old_stop, new_stop)
        self.assertEqual(self.adapter.orders[new_stop]["status"], "TRIGGER PENDING")
        events = [x["event_type"] for x in self.engine.list_positions()[0]["events"]]
        self.assertIn("PROTECTIVE_STOP_RECREATED", events)

    def test_lost_exit_response_recovers_by_stable_tag_without_duplicate(self):
        opened = self.engine.open_position(self.request("presenter-exit-recovery"), self.adapter)
        pid = opened["position"]["id"]
        self.adapter.raise_after_exit_accept = True
        result = self.engine.full_exit(pid, self.adapter, reason="PRESENTER_FULL")
        self.assertEqual(result["position"]["status"], "CLOSED")
        exits = [item for item in self.adapter.orders.values() if str(item.get("tag", "")).startswith("QPX")]
        self.assertEqual(len(exits), 1)

    def test_restart_recovers_pending_exit_by_tag_without_resubmitting(self):
        opened = self.engine.open_position(self.request("presenter-exit-restart"), self.adapter)
        pid = opened["position"]["id"]
        self.adapter.raise_after_exit_accept = True
        self.adapter.fail_exit_lookup_after_accept = True
        with self.assertRaisesRegex(RuntimeError, "outcome is unknown"):
            self.engine.full_exit(pid, self.adapter, reason="PRESENTER_FULL")
        state = self.engine.get_position(pid)
        self.assertEqual(state["status"], "CRITICAL_RECOVERY")
        # Simulate process restart: a fresh executor reopens the same journal.
        restarted = BrokerAutoExecution(self.db)
        recovered = restarted.reconcile_position(pid, self.adapter)
        self.assertEqual(recovered["position"]["status"], "CLOSED")
        exits = [item for item in self.adapter.orders.values() if str(item.get("tag", "")).startswith("QPX")]
        self.assertEqual(len(exits), 1)

    def test_partial_entry_fill_is_cancelled_then_protected_at_confirmed_quantity(self):
        class PartialEntry(FakeOrderAdapter):
            def place_entry(self, *, symbol, token, quantity, tag):
                order_id = self._id("entry")
                self.orders[order_id] = {"status":"PARTIALLY FILLED","filled_quantity":2,"average_price":99.5,"quantity":quantity,"tag":tag}
                return order_id
        adapter = PartialEntry()
        result = self.engine.open_position(self.request("presenter-partial-entry"), adapter)
        self.assertEqual(result["position"]["status"], "OPEN")
        self.assertEqual(result["position"]["quantity"], 2)
        stop_id = result["position"]["stop_order_id"]
        self.assertEqual(adapter.orders[stop_id]["quantity"], 2)
        self.assertEqual(adapter.orders[next(k for k in adapter.orders if k.startswith("entry-"))]["status"], "CANCELLED")

    def test_partial_entry_cancel_timeout_keeps_fill_protected_and_restart_recovers(self):
        class PartialEntry(FakeOrderAdapter):
            def place_entry(self, *, symbol, token, quantity, tag):
                order_id = self._id("entry")
                self.orders[order_id] = {"status":"PARTIALLY FILLED","filled_quantity":2,"average_price":99.5,"quantity":quantity,"tag":tag}
                self.fail_cancel_order_once = order_id
                self.cancel_fail_remaining = 2
                return order_id
        adapter = PartialEntry()
        first = self.engine.open_position(self.request("presenter-partial-cancel-recovery"), adapter)
        self.assertEqual(first["position"]["status"], "CRITICAL_RECOVERY")
        self.assertEqual(first["position"]["quantity"], 2)
        stop_id = first["position"]["stop_order_id"]
        self.assertTrue(stop_id)
        self.assertEqual(adapter.orders[stop_id]["status"], "TRIGGER PENDING")
        entry_id = first["position"]["entry_order_id"]
        adapter.orders[entry_id]["status"] = "CANCELLED"
        restarted = BrokerAutoExecution(self.db)
        recovered = restarted.reconcile_position(first["position"]["id"], adapter)
        self.assertEqual(recovered["position"]["status"], "OPEN")
        self.assertEqual(recovered["position"]["quantity"], 2)
        self.assertEqual(recovered["position"]["stop_order_id"], stop_id)

    def test_entry_reject_is_persisted_without_false_open_position(self):
        class Rejecting(FakeOrderAdapter):
            def place_entry(self, *, symbol, token, quantity, tag):
                order_id = self._id("entry")
                self.orders[order_id] = {"status":"REJECTED","filled_quantity":0,"average_price":0,"tag":tag}
                return order_id
        adapter = Rejecting()
        result = self.engine.open_position(self.request("presenter-004"), adapter)
        self.assertEqual(result["position"]["status"], "REJECTED")

    def test_invalid_risk_geometry_is_rejected_before_broker_order(self):
        request = self.request("presenter-005")
        request.stop_loss = 110
        with self.assertRaises(ValueError):
            self.engine.open_position(request, self.adapter)
        self.assertEqual(len(self.adapter.orders), 0)


if __name__ == "__main__":
    unittest.main()
