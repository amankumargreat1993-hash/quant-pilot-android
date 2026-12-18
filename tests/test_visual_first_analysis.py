import asyncio
import base64
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
import main  # noqa: E402
import mt5_stream_review  # noqa: E402


def frame(now_ms, delta=0):
    raw = b"\xff\xd8test-jpeg\xff\xd9"
    return {"captured_at_unix_ms": now_ms - delta,
            "image_data_url": "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")}


class VisualFirstAnalysisIntegrationTests(unittest.TestCase):
    def test_nse_analysis_sends_multiple_frames_and_requires_frame_citations(self):
        now = int(time.time() * 1000)
        observed = {"underlying": "NIFTY", "direction": "BUY", "option_type": "CE", "strike": "25000",
                    "entry": "120", "stop_loss": "100", "target": "160"}
        evidence = {key: {"source": "FRAME", "frame_index": 1, "confidence": 93,
                          "observed_value": observed[key], "evidence": f"visible {key} field: {observed[key]}"}
                    for key in observed}
        model = {
            "decision": "REVIEW_SIGNAL", "confidence": 95,
            "content_state": "LIVE_MARKET_CONTENT", "underlying": "NIFTY", "option_type": "CE",
            "strike": 25000, "direction": "BUY", "entry": 120, "stop_loss": 100, "target": 160,
            "missing_fields": [], "contradictions": [], "evidence": ["current chart and labelled levels visible"],
            "field_evidence": evidence,
            "visual_profile": {"layout_type": "TRADINGVIEW_CHART", "signal_presentation": "COLOURED_ZONES",
                               "platform_label": "TradingView", "panels": [], "stable_visual_cues": ["right price axis"],
                               "colour_semantics_explicit": True, "profile_confidence": 91},
        }
        mock = AsyncMock(return_value=json.dumps(model))
        body = main.StreamAnalysisBody(
            transcript="", underlying="NIFTY", source_asset="NIFTY", capture_source="YOUTUBE_DIRECT_STREAM",
            frame_evidence=[frame(now, 1800), frame(now, 400)],
        )
        with patch.object(main, "local_ai_enabled", return_value=True), \
             patch.object(main, "ollama_chat_json", mock), \
             patch.object(main, "vision_model_name", return_value="qwen3-vl-2b"):
            result = asyncio.run(main.analyze_stream(body))
        self.assertEqual(result["decision"], "REVIEW_SIGNAL")
        self.assertEqual(result["visual_frame_count"], 2)
        self.assertEqual(result["visual_profile"]["layout_type"], "TRADINGVIEW_CHART")
        self.assertEqual(set(result["field_evidence"]), set(evidence))
        self.assertEqual(len(mock.await_args.kwargs["image_data_urls"]), 2)

    def test_nse_analysis_rejects_model_price_not_matching_frame_observation(self):
        now = int(time.time() * 1000)
        observed = {"underlying": "NIFTY", "direction": "BUY", "option_type": "CE", "strike": "25000",
                    "entry": "125", "stop_loss": "100", "target": "160"}
        evidence = {key: {"source": "FRAME", "frame_index": 0, "confidence": 94,
                          "observed_value": value, "evidence": f"frame label {value}"}
                    for key, value in observed.items()}
        model = {"decision": "REVIEW_SIGNAL", "confidence": 96, "content_state": "LIVE_MARKET_CONTENT",
                 "underlying": "NIFTY", "option_type": "CE", "strike": 25000, "direction": "BUY",
                 "entry": 120, "stop_loss": 100, "target": 160, "missing_fields": [],
                 "contradictions": [], "field_evidence": evidence}
        mock = AsyncMock(return_value=json.dumps(model))
        body = main.StreamAnalysisBody(transcript="", underlying="NIFTY", source_asset="NIFTY",
            capture_source="YOUTUBE_DIRECT_STREAM", frame_evidence=[frame(now)])
        with patch.object(main, "local_ai_enabled", return_value=True), \
             patch.object(main, "ollama_chat_json", mock), \
             patch.object(main, "vision_model_name", return_value="qwen3-vl-2b"):
            result = asyncio.run(main.analyze_stream(body))
        self.assertEqual(result["decision"], "WAIT")
        self.assertTrue(any("entry does not match" in item for item in result["contradictions"]))

    def test_nse_analysis_without_visual_evidence_is_wait(self):
        now = int(time.time() * 1000)
        model = {
            "decision": "REVIEW_SIGNAL", "confidence": 99,
            "content_state": "LIVE_MARKET_CONTENT", "underlying": "NIFTY", "option_type": "CE",
            "strike": 25000, "direction": "BUY", "entry": 120, "stop_loss": 100, "target": 160,
            "missing_fields": [], "contradictions": [], "field_evidence": {},
        }
        mock = AsyncMock(return_value=json.dumps(model))
        body = main.StreamAnalysisBody(
            transcript="BUY NIFTY CE entry 120 stop 100 target 160", underlying="NIFTY", source_asset="NIFTY",
            capture_source="YOUTUBE_DIRECT_STREAM", frame_evidence=[frame(now)],
        )
        with patch.object(main, "local_ai_enabled", return_value=True), \
             patch.object(main, "ollama_chat_json", mock), \
             patch.object(main, "vision_model_name", return_value="qwen3-vl-2b"):
            result = asyncio.run(main.analyze_stream(body))
        self.assertEqual(result["decision"], "WAIT")
        self.assertTrue(set(("underlying", "direction", "option_type", "strike", "entry", "stop_loss", "target")).issubset(set(result["missing_fields"])))

    def test_mt5_analysis_sends_multiple_frames_and_reports_visual_evidence(self):
        now = int(time.time() * 1000)
        observed = {"symbol": "XAUUSD.a", "direction": "BUY", "entry": "2000", "stop_loss": "1990", "target": "2020"}
        evidence = {key: {"source": "FRAME", "frame_index": 1, "confidence": 91,
                          "observed_value": observed[key], "evidence": f"active chart {key} label: {observed[key]}"}
                    for key in observed}
        model = {
            "decision": "REVIEW_SIGNAL", "confidence": 95, "current_call": True,
            "content_state": "LIVE_MARKET_CONTENT",
            "signal": {"symbol": "XAUUSD.a", "direction": "BUY", "entry": 2000, "stop_loss": 1990, "target": 2020},
            "field_evidence": evidence,
            "visual_profile": {"layout_type": "MT5_CHART", "signal_presentation": "CHART_ANNOTATIONS",
                               "platform_label": "MetaTrader 5", "panels": [], "stable_visual_cues": [],
                               "colour_semantics_explicit": True, "profile_confidence": 90},
        }
        mock = AsyncMock(return_value=json.dumps(model))
        body = mt5_stream_review.MT5StreamAnalysisBody(
            transcript="", symbol="XAUUSD.a", session_id="channel-mt5-abc",
            frame_evidence=[frame(now, 1400), frame(now, 300)],
        )
        with patch.object(mt5_stream_review, "local_ai_enabled", return_value=True), \
             patch.object(mt5_stream_review, "ollama_chat_json", mock), \
             patch.object(mt5_stream_review, "vision_model_name", return_value="qwen3-vl-2b"):
            result = asyncio.run(mt5_stream_review.analyze_mt5_stream(body))
        self.assertEqual(result["decision"], "REVIEW_SIGNAL")
        self.assertEqual(result["visual_frame_count"], 2)
        self.assertEqual(len(mock.await_args.kwargs["image_data_urls"]), 2)

    def test_mt5_analysis_rejects_price_not_matching_frame_observation(self):
        now = int(time.time() * 1000)
        observed = {"symbol": "XAUUSD.a", "direction": "BUY", "entry": "2010", "stop_loss": "1990", "target": "2020"}
        evidence = {key: {"source": "FRAME", "frame_index": 0, "confidence": 93,
                          "observed_value": value, "evidence": f"frame value {value}"}
                    for key, value in observed.items()}
        model = {"decision": "REVIEW_SIGNAL", "confidence": 96, "current_call": True,
                 "content_state": "LIVE_MARKET_CONTENT",
                 "signal": {"symbol": "XAUUSD.a", "direction": "BUY", "entry": 2000, "stop_loss": 1990, "target": 2020},
                 "field_evidence": evidence}
        mock = AsyncMock(return_value=json.dumps(model))
        body = mt5_stream_review.MT5StreamAnalysisBody(symbol="XAUUSD.a", session_id="channel-mt5-abc",
            frame_evidence=[frame(now)])
        with patch.object(mt5_stream_review, "local_ai_enabled", return_value=True), \
             patch.object(mt5_stream_review, "ollama_chat_json", mock), \
             patch.object(mt5_stream_review, "vision_model_name", return_value="qwen3-vl-2b"):
            result = asyncio.run(mt5_stream_review.analyze_mt5_stream(body))
        self.assertEqual(result["decision"], "WAIT")
        self.assertTrue(any("entry does not match" in item for item in result["contradictions"]))

    def test_mt5_analysis_requires_visual_field_citations(self):
        now = int(time.time() * 1000)
        model = {
            "decision": "REVIEW_SIGNAL", "confidence": 98, "current_call": True,
            "content_state": "LIVE_MARKET_CONTENT",
            "signal": {"symbol": "XAUUSD.a", "direction": "BUY", "entry": 2000, "stop_loss": 1990, "target": 2020},
            "field_evidence": {},
        }
        mock = AsyncMock(return_value=json.dumps(model))
        body = mt5_stream_review.MT5StreamAnalysisBody(
            symbol="XAUUSD.a", session_id="channel-mt5-abc", frame_evidence=[frame(now)],
        )
        with patch.object(mt5_stream_review, "local_ai_enabled", return_value=True), \
             patch.object(mt5_stream_review, "ollama_chat_json", mock), \
             patch.object(mt5_stream_review, "vision_model_name", return_value="qwen3-vl-2b"):
            result = asyncio.run(mt5_stream_review.analyze_mt5_stream(body))
        self.assertEqual(result["decision"], "WAIT")
        self.assertTrue(set(("symbol", "direction", "entry", "stop_loss", "target")).issubset(set(result["missing_fields"])))


if __name__ == "__main__":
    unittest.main()
