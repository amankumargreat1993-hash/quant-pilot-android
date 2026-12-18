import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from broker_adapters import AngelOneOrderAdapter, KiteOrderAdapter  # noqa: E402


class FakeKite:
    VARIETY_REGULAR = "regular"
    EXCHANGE_NFO = "NFO"
    TRANSACTION_TYPE_BUY = "BUY"
    TRANSACTION_TYPE_SELL = "SELL"
    PRODUCT_MIS = "MIS"
    ORDER_TYPE_MARKET = "MARKET"
    ORDER_TYPE_SL = "SL"
    VALIDITY_DAY = "DAY"

    def __init__(self):
        self.placed = []
        self.modified = []

    def place_order(self, **kwargs):
        self.placed.append(kwargs)
        return f"K{len(self.placed)}"

    def modify_order(self, **kwargs):
        self.modified.append(kwargs)
        return kwargs["order_id"]


class BrokerAdapterTests(unittest.TestCase):
    def test_kite_stop_prices_use_actual_tick_size_and_bounded_sl_limit_buffer(self):
        client = FakeKite()
        adapter = KiteOrderAdapter(client)
        adapter.place_stop(symbol="NIFTYTEST", token=1, quantity=25, stop=101.26, tag="QPSLTEST", tick_size=0.10)
        order = client.placed[0]
        self.assertEqual(order["order_type"], "SL")
        self.assertAlmostEqual(order["trigger_price"], 101.3)
        self.assertAlmostEqual(order["price"], 100.2)
        self.assertAlmostEqual(order["trigger_price"] / 0.10, round(order["trigger_price"] / 0.10))
        self.assertLess(order["price"], order["trigger_price"])

    def test_kite_stop_modification_uses_actual_tick_size(self):
        client = FakeKite()
        adapter = KiteOrderAdapter(client)
        adapter.modify_stop(order_id="K-existing", symbol="NIFTYTEST", token=1,
                            quantity=25, stop=102.24, tick_size=0.05)
        order = client.modified[0]
        self.assertEqual(order["order_type"], "SL")
        self.assertAlmostEqual(order["trigger_price"], 102.25)
        self.assertAlmostEqual(order["price"] / 0.05, round(order["price"] / 0.05))

    def test_angel_stop_uses_market_stop_and_tick_rounded_trigger(self):
        seen = {}
        def post(path, body):
            seen.update(path=path, body=body)
            return {"data": {"orderid": "A-1"}}
        adapter = AngelOneOrderAdapter(post, lambda path: {"data": []}, lambda symbol, token: 100.0)
        order_id = adapter.place_stop(symbol="BANKNIFTYTEST", token=2, quantity=30,
                                      stop=99.97, tag="QPSL", tick_size=0.05)
        self.assertEqual(order_id, "A-1")
        self.assertEqual(seen["body"]["ordertype"], "STOPLOSS_MARKET")
        self.assertEqual(seen["body"]["triggerprice"], "100.0")


if __name__ == "__main__":
    unittest.main()
