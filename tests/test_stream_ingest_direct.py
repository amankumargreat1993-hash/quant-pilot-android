import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from stream_ingest import (  # noqa: E402
    AUDIO_CHUNK_BYTES,
    FORMAT,
    build_gemini_setup,
    build_transcript_identity,
    ffmpeg_headers,
    pop_mjpeg_frame,
    source_asset_matches,
)


class StreamIngestHelpersTest(unittest.TestCase):
    def test_mjpeg_parser_returns_complete_frames_and_keeps_partial(self):
        first = b"\xff\xd8FIRST\xff\xd9"
        second = b"\xff\xd8SECOND\xff\xd9"
        buffer = bytearray(b"junk" + first + second[:5])
        self.assertEqual(pop_mjpeg_frame(buffer), first)
        self.assertEqual(pop_mjpeg_frame(buffer), None)
        buffer.extend(second[5:])
        self.assertEqual(pop_mjpeg_frame(buffer), second)
        self.assertEqual(buffer, bytearray())

    def test_mjpeg_parser_preserves_split_start_marker(self):
        buffer = bytearray(b"junk\xff")
        self.assertIsNone(pop_mjpeg_frame(buffer))
        self.assertEqual(buffer, bytearray(b"\xff"))
        buffer.extend(b"\xd8X\xff\xd9")
        self.assertEqual(pop_mjpeg_frame(buffer), b"\xff\xd8X\xff\xd9")


    def test_youtube_format_requires_verified_480p_to_720p_video(self):
        self.assertIn("height>=480", FORMAT)
        self.assertIn("height<=720", FORMAT)
        self.assertNotIn("best/", FORMAT)
        source = (BACKEND / "stream_ingest.py").read_text(encoding="utf-8")
        self.assertIn("if video_height < 480:", source)
        self.assertIn("--max-side", source)

    def test_source_asset_mismatch(self):
        self.assertTrue(source_asset_matches("NIFTY", "NIFTY"))
        self.assertFalse(source_asset_matches("XAUUSD", "NIFTY"))
        self.assertTrue(source_asset_matches("nifty", "NIFTY"))

    def test_ingest_segment_id_matches_backend_validator_for_punctuation_and_hindi(self):
        from presenter_commands import make_segment_id
        text = "Buy NIFTY 25,000 CE NOW!\u0939\u093e\u0902"
        metadata = build_transcript_identity("session-123456", 7, 1765944000000, text)
        self.assertEqual(metadata["source_segment_id"],
                         make_segment_id("session-123456", 7, 1765944000000, text))
        self.assertEqual(len(metadata["segment_sha256"]), 64)

    def test_gemini_setup_matches_existing_live_proxy_protocol(self):
        setup = build_gemini_setup("gemini-3.8-live", "XAUUSD", "NIFTY")
        payload = setup["setup"]
        self.assertEqual(payload["model"], "models/gemini-3.8-live")
        self.assertEqual(payload["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertIn("inputAudioTranscription", payload)
        self.assertEqual(payload["realtimeInputConfig"]["turnCoverage"], "TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO")
        self.assertIn("XAUUSD", payload["systemInstruction"]["parts"][0]["text"])

    def test_mt5_gemini_setup_uses_exact_terminal_symbol_context(self):
        setup = build_gemini_setup(
            "gemini-3.8-live", "XAUUSD.a", "NIFTY", "", "",
            market_type="MT5", mt5_symbol="XAUUSD.a",
        )
        prompt = setup["setup"]["systemInstruction"]["parts"][0]["text"]
        self.assertIn("IC Markets MetaTrader 5", prompt)
        self.assertIn("XAUUSD.a", prompt)
        self.assertIn("Do not map prices to NIFTY/BANKNIFTY options", prompt)

    def test_audio_chunk_is_100ms_16khz_mono_pcm16(self):
        self.assertEqual(AUDIO_CHUNK_BYTES, 3200)

    def test_header_sanitization(self):
        result = ffmpeg_headers({"User-Agent": "TestAgent", "X-Bad": "bad\r\nInjected: yes"})
        self.assertEqual(result, "User-Agent: TestAgent\r\n")

    def test_mt5_stream_logging_reflects_automatic_mode(self):
        source = Path(__file__).resolve().parents[1] / "backend" / "stream_ingest.py"
        text = source.read_text(encoding="utf-8")
        self.assertIn("automatic DEMO/LIVE routing", text)
        self.assertNotIn("operator must approve a candidate", text)

    def test_installed_backend_routes_direct_source_by_mode_without_manual_approval(self):
        main_file = BACKEND / "main.py"
        if not main_file.exists():
            self.skipTest("Run after applying the patch to the QUANT PILOT checkout.")
        source = main_file.read_text(encoding="utf-8")
        self.assertIn('capture_source: str = Field(default="ANDROID_SCREEN"', source)
        self.assertIn('REAL_EXECUTION_RELEASED = True', source)
        # The general AI reviewer is advisory only. Demo execution is wired
        # only through the separately authenticated presenter-command path.
        self.assertIn('AI reviewer is advisory only. Execution requires a separate explicit, current, validated presenter instruction', source)
        self.assertIn('async def process_presenter_segment', source)
        self.assertIn('validate_presenter_command(', source)
        self.assertIn('auto_execute_real_stream if mode == "LIVE" else auto_execute_demo_stream', source)
        self.assertIn('REAL_EXECUTION_RELEASED = True', source)
        self.assertIn('def auto_execute_real_stream(', source)
        self.assertIn('manual_approval_required\": False', source)
        self.assertNotIn('if selected_mode == "DEMO" and decision == "REVIEW_SIGNAL":', source)

    def test_live_error_labelled_worker_keeps_its_shared_ai_review_slot(self):
        from stream_ingest import review_eligible_session
        self.assertTrue(review_eligible_session({"pid_alive": True, "status": "ERROR"}))
        self.assertTrue(review_eligible_session({"pid_alive": True, "status": "RECONNECTING"}))
        self.assertFalse(review_eligible_session({"pid_alive": False, "status": "LIVE"}))
        self.assertFalse(review_eligible_session({"pid_alive": True, "status": "STOPPED"}))

    def test_shared_review_slots_stagger_two_workers(self):
        from stream_ingest import next_shared_review_delay
        first = next_shared_review_delay(["a-stream", "b-stream"], "a-stream", 10.0, 45.0)
        second = next_shared_review_delay(["a-stream", "b-stream"], "b-stream", 10.0, 45.0)
        self.assertEqual(first[1:], (2, 0))
        self.assertEqual(second[1:], (2, 1))
        self.assertAlmostEqual(first[0], 80.0)
        self.assertAlmostEqual(second[0], 35.0)
        self.assertGreater(abs(first[0] - second[0]), 1.0)

    def test_shared_review_scheduler_remains_single_feed_when_alone(self):
        from stream_ingest import next_shared_review_delay
        delay, count, slot = next_shared_review_delay(["one-stream"], "one-stream", 10.0, 45.0)
        self.assertEqual(count, 1)
        self.assertEqual(slot, 0)
        self.assertAlmostEqual(delay, 35.0)

    def test_shared_review_slots_preserve_worker_start_order(self):
        from stream_ingest import next_shared_review_delay
        first = next_shared_review_delay(["older-feed", "newer-feed"], "older-feed", 10.0, 45.0)
        second = next_shared_review_delay(["older-feed", "newer-feed"], "newer-feed", 10.0, 45.0)
        self.assertEqual(first[2], 0)
        self.assertEqual(second[2], 1)
        # Inserting a new ID alphabetically before the first must not reshuffle
        # slots when the manager passes the original worker start-time order.
        new_first = next_shared_review_delay(["older-feed", "aaa-new-feed", "newer-feed"], "older-feed", 10.0, 45.0)
        new_last = next_shared_review_delay(["older-feed", "aaa-new-feed", "newer-feed"], "newer-feed", 10.0, 45.0)
        self.assertEqual(new_first[2], 0)
        self.assertEqual(new_last[2], 2)

    def test_shared_review_spacing_increases_with_cpu_and_memory_pressure(self):
        from stream_ingest import adaptive_review_spacing
        baseline = adaptive_review_spacing(45.0, 20.0, 20.0, 4000.0)
        pressured = adaptive_review_spacing(45.0, 20.0, 90.0, 1000.0)
        self.assertGreaterEqual(baseline, 45.0)
        self.assertGreater(pressured, baseline)
        self.assertLessEqual(pressured, 240.0)


if __name__ == "__main__":
    unittest.main()
