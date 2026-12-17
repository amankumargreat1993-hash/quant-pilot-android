import unittest
from backend.multimodal_trade_engine import (
    AudioEvidence, ChartEvidence, Intent, MultimodalTradeEngine, TradeState,
)


class MultimodalEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = MultimodalTradeEngine()

    def index(self, ts=100):
        return ChartEvidence(ts, "INDEX", "NIFTY", "BUY", 25000, 24900, 25200,
                             97, "idx-zone-1", True, True)

    def option(self, ts=100):
        return ChartEvidence(ts, "OPTION", "NIFTY 25000 CE", "BUY", 120, 110, 145,
                             98, "opt-zone-1", True, True, "NIFTY 25000 CE")

    def test_option_entry_requires_both_index_and_option_charts(self):
        self.assertIsNone(self.engine.observe_chart(self.option(), now=100))
        self.engine.observe_chart(self.index(), now=100)
        intent = self.engine.observe_chart(self.option(), now=100)
        self.assertEqual(intent.intent, Intent.ENTER)
        self.assertEqual(intent.symbol, "NIFTY 25000 CE")
        self.assertEqual(intent.stop_loss, 110)

    def test_never_uses_index_prices_as_option_premium(self):
        self.engine.observe_chart(self.index(), now=100)
        intent = self.engine.observe_chart(self.option(), now=100)
        self.assertEqual(intent.stop_loss, 110)
        self.assertNotEqual(intent.stop_loss, 24900)

    def test_direction_mismatch_blocks(self):
        self.engine.observe_chart(self.index(), now=100)
        opt = self.option()
        opt.direction = "SELL"
        self.assertIsNone(self.engine.observe_chart(opt, now=100))

    def test_uncalibrated_or_stale_visual_blocks(self):
        ev = self.option()
        ev.scale_calibrated = False
        self.engine.observe_chart(self.index(), now=100)
        self.assertIsNone(self.engine.observe_chart(ev, now=100))
        ev.scale_calibrated = True
        self.assertIsNone(self.engine.observe_chart(ev, now=110))

    def test_bad_price_geometry_blocks(self):
        self.engine.observe_chart(self.index(), now=100)
        ev = self.option()
        ev.stop_loss = 130
        self.assertIsNone(self.engine.observe_chart(ev, now=100))

    def test_audio_breakeven_tightens_stop(self):
        self.engine.observe_chart(self.index(), now=100)
        entry = self.engine.observe_chart(self.option(), now=100)
        self.engine.broker_update(status="FILLED", confirmed=True, intent_key=entry.idempotency_key)
        out = self.engine.observe_audio(AudioEvidence(101, "SL to entry now", 95), now=101)
        self.assertEqual(out.intent, Intent.MOVE_SL)
        self.assertEqual(out.stop_loss, 120)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.ENTERED.value)
        self.engine.broker_update(status="MODIFIED", confirmed=True, intent_key=out.idempotency_key)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.BREAKEVEN.value)

    def test_audio_partial_and_full_exit(self):
        self.engine.observe_chart(self.index(), now=100)
        entry = self.engine.observe_chart(self.option(), now=100)
        self.engine.broker_update(status="FILLED", confirmed=True, intent_key=entry.idempotency_key)
        part = self.engine.observe_audio(AudioEvidence(101, "book half partial profit", 95), now=101)
        self.assertEqual(part.intent, Intent.PARTIAL_EXIT)
        self.assertEqual(part.fraction, 0.5)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.ENTERED.value)
        self.engine.broker_update(status="PARTIAL", confirmed=True, intent_key=part.idempotency_key)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.PARTIAL.value)
        close = self.engine.observe_audio(AudioEvidence(102, "exit full now", 95), now=102)
        self.assertEqual(close.intent, Intent.FULL_EXIT)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.PARTIAL.value)
        self.engine.broker_update(status="CLOSED", confirmed=True, intent_key=close.idempotency_key)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.CLOSED.value)

    def test_audio_cannot_manage_without_active_trade(self):
        self.assertIsNone(self.engine.observe_audio(AudioEvidence(101, "exit full"), now=101))

    def test_live_mode_hard_blocked(self):
        engine = MultimodalTradeEngine(mode="REAL")
        engine.observe_chart(engine.index if False else ChartEvidence(
            100, "MT5", "XAUUSD", "BUY", 2000, 1990, 2020, 99, "x", True, True), now=100)
        self.assertEqual(engine.snapshot()["state"], TradeState.WATCHING.value)

    def test_broker_confirmation_required_for_entered_state(self):
        self.engine.observe_chart(self.index(), now=100)
        entry = self.engine.observe_chart(self.option(), now=100)
        self.engine.broker_update(status="FILLED", fill_price=121, confirmed=False, intent_key=entry.idempotency_key)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.READY.value)
        self.engine.broker_update(status="FILLED", fill_price=121, confirmed=True, intent_key=entry.idempotency_key)
        self.assertEqual(self.engine.snapshot()["state"], TradeState.ENTERED.value)


if __name__ == "__main__":
    unittest.main()
