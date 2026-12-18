import base64
import sys
import time
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from visual_stream_context import (  # noqa: E402
    prepare_visual_frames, normalize_visual_profile, normalize_field_evidence,
    missing_visual_fields, build_visual_profile_instruction, same_broadcast,
    validate_signal_field_evidence,
)


class VisualStreamContextTests(unittest.TestCase):
    def _frame(self, captured_at_ms=None, payload=b"\xff\xd8jpeg\xff\xd9"):
        return {
            "captured_at_unix_ms": int(captured_at_ms if captured_at_ms is not None else time.time() * 1000),
            "image_data_url": "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii"),
        }

    def test_frame_evidence_is_sorted_and_server_timed(self):
        now = int(time.time() * 1000)
        frames = prepare_visual_frames([self._frame(now - 500), self._frame(now - 2500)], now_ms=now)
        self.assertEqual(len(frames), 2)
        self.assertLess(frames[0]["captured_at_unix_ms"], frames[1]["captured_at_unix_ms"])
        self.assertGreaterEqual(frames[0]["frame_age_seconds"], frames[1]["frame_age_seconds"])

    def test_stale_future_invalid_and_oversized_frames_are_dropped(self):
        now = int(time.time() * 1000)
        frames = [
            self._frame(now - 30_000),
            self._frame(now + 60_000),
            {"captured_at_unix_ms": now, "image_data_url": "https://example.invalid/frame.jpg"},
            self._frame(now, b"x" * 1_350_001),
        ]
        self.assertEqual(prepare_visual_frames(frames, now_ms=now), [])

    def test_frame_count_is_bounded_to_four(self):
        now = int(time.time() * 1000)
        frames = prepare_visual_frames([self._frame(now - i * 100) for i in range(8)], now_ms=now)
        self.assertEqual(len(frames), 4)

    def test_profile_keeps_layout_not_old_prices(self):
        profile = normalize_visual_profile({
            "layout_type": "TRADINGVIEW_CHART",
            "signal_presentation": "COLOURED_ZONES",
            "platform_label": "TradingView",
            "panels": [{"role": "active chart", "asset_label": "XAUUSD", "timeframe_label": "5m", "location": "left main panel"}],
            "stable_visual_cues": ["red rectangle zone", "target 2350.5", "green line label"],
            "colour_semantics_explicit": True,
            "profile_confidence": 88,
        })
        serialized = str(profile)
        self.assertNotIn("2350.5", serialized)
        self.assertIn("TRADINGVIEW_CHART", serialized)
        self.assertIn("red rectangle zone", serialized)

    def test_field_evidence_must_cite_real_recent_frame_index(self):
        now = int(time.time() * 1000)
        frames = prepare_visual_frames([self._frame(now - 1000)], now_ms=now)
        evidence = {
            "entry": {"source": "FRAME", "frame_index": 0, "confidence": 91, "observed_value": "102", "evidence": "entry label 102"},
            "target": {"source": "AUDIO", "frame_index": 0, "confidence": 99, "evidence": "speaker said 120"},
            "stop_loss": {"source": "FRAME", "frame_index": 4, "confidence": 99, "observed_value": "95", "evidence": "SL label 95"},
            "underlying": {"source": "FRAME", "frame_index": 0, "confidence": 60, "evidence": "NIFTY"},
        }
        cleaned = normalize_field_evidence(evidence, frames)
        self.assertEqual(set(cleaned), {"entry"})
        self.assertEqual(cleaned["entry"]["captured_at_unix_ms"], frames[0]["captured_at_unix_ms"])

    def test_current_trade_fields_must_be_cited_to_newest_frame(self):
        now = int(time.time() * 1000)
        frames = prepare_visual_frames([self._frame(now - 1800), self._frame(now - 200)], now_ms=now)
        evidence = {
            "entry": {"source": "FRAME", "frame_index": 0, "confidence": 99, "evidence": "old entry 100"},
            "stop_loss": {"source": "FRAME", "frame_index": 1, "confidence": 91, "observed_value": "95", "evidence": "current SL 95"},
        }
        cleaned = normalize_field_evidence(evidence, frames)
        self.assertEqual(set(cleaned), {"stop_loss"})

    def test_all_mandatory_fields_need_visual_evidence_for_entry(self):
        observed = {"underlying": "NIFTY", "direction": "BUY", "option_type": "CE", "strike": "25000",
                    "entry": "120", "stop_loss": "100", "target": "160"}
        evidence = {key: {"source": "FRAME", "frame_index": 0, "confidence": 90,
                          "frame_age_seconds": 1, "captured_at_unix_ms": 1_800_000_000_000,
                          "observed_value": observed[key], "evidence": f"visible {key} label {observed[key]}"}
                    for key in observed}
        self.assertEqual(missing_visual_fields(evidence, "NSE_OPTIONS"), [])
        evidence.pop("stop_loss")
        self.assertEqual(missing_visual_fields(evidence, "NSE_OPTIONS"), ["stop_loss"])


    def test_model_value_must_match_literal_frame_observation(self):
        signal = {"underlying": "NIFTY", "direction": "BUY", "option_type": "CE", "strike": 25000,
                  "entry": 120, "stop_loss": 100, "target": 160}
        evidence = {
            "underlying": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "NIFTY", "evidence": "underlying NIFTY"},
            "direction": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "BUY", "evidence": "BUY label"},
            "option_type": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "CE", "evidence": "CE label"},
            "strike": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "25000", "evidence": "strike 25000"},
            "entry": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "125", "evidence": "entry 125"},
            "stop_loss": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "100", "evidence": "SL 100"},
            "target": {"source": "FRAME", "frame_index": 0, "confidence": 95, "observed_value": "160", "evidence": "target 160"},
        }
        missing, contradictions = validate_signal_field_evidence(signal, evidence, "NSE_OPTIONS")
        self.assertEqual(missing, [])
        self.assertTrue(any("entry does not match" in item for item in contradictions))

    def test_audio_must_match_exact_broadcast_after_channel_reconnect(self):
        self.assertTrue(same_broadcast("video-123", "video-123", required=True))
        self.assertFalse(same_broadcast("video-123", "video-previous", required=True))
        self.assertFalse(same_broadcast("video-123", None, required=True))
        self.assertFalse(same_broadcast(None, "video-123", required=True))

    def test_profile_instruction_explicitly_says_layout_only(self):
        text = build_visual_profile_instruction({"layout_type": "EXCEL_OR_TRADE_LOG"})
        self.assertIn("never price data", text.lower())


if __name__ == "__main__":
    unittest.main()
