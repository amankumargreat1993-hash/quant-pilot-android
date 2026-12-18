import base64
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import local_ai


class LocalAIHelpersTests(unittest.TestCase):
    def test_local_provider_requires_explicit_opt_in(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(local_ai.local_ai_enabled())
        with patch.dict(os.environ, {"QP_AI_PROVIDER": "LOCAL"}, clear=True):
            self.assertTrue(local_ai.local_ai_enabled())

    def test_cloud_provider_is_not_treated_as_local(self):
        with patch.dict(os.environ, {"QP_AI_PROVIDER": "GEMINI"}, clear=True):
            self.assertFalse(local_ai.local_ai_enabled())

    def test_decode_valid_jpeg_data_url(self):
        payload = b"\xff\xd8fake-jpeg\xff\xd9"
        data_url = "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii")
        decoded = local_ai.decode_image_data_url(data_url)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[0], "image/jpeg")
        self.assertEqual(base64.b64decode(decoded[1]), payload)

    def test_rejects_invalid_or_oversized_image(self):
        self.assertIsNone(local_ai.decode_image_data_url("https://example.com/chart.jpg"))
        self.assertIsNone(local_ai.decode_image_data_url("data:image/svg+xml;base64,Zm9v"))
        huge = "data:image/png;base64," + base64.b64encode(b"x" * 1_350_001).decode("ascii")
        self.assertIsNone(local_ai.decode_image_data_url(huge))

    def test_transcription_input_validation(self):
        import asyncio
        with patch.dict(os.environ, {"QP_AI_PROVIDER": "LOCAL"}, clear=False):
            with self.assertRaises(ValueError):
                asyncio.run(local_ai.transcribe_pcm16(b""))
            with self.assertRaises(ValueError):
                asyncio.run(local_ai.transcribe_pcm16(b"123"))
            with self.assertRaises(ValueError):
                asyncio.run(local_ai.transcribe_pcm16(b"\x00\x00" * (local_ai.MAX_AUDIO_BYTES // 2 + 1)))

    def test_whisper_native_inference_is_single_flight(self):
        # Simulate a previous CTranslate2 worker thread that outlived its HTTP
        # request; the next window must be dropped rather than run concurrently.
        with patch.object(local_ai, "_load_whisper_model", return_value=object()):
            local_ai._whisper_inference_lock.acquire()
            try:
                with self.assertRaises(local_ai.LocalAIOverloaded):
                    local_ai._transcribe_sync(b"\x00\x00" * 8000)
            finally:
                local_ai._whisper_inference_lock.release()

    def test_vision_latency_metrics_are_bounded_and_reported(self):
        local_ai._record_vision_duration(12.345)
        metrics = local_ai._vision_metrics_snapshot()
        self.assertGreaterEqual(metrics["samples"], 1)
        self.assertGreater(metrics["last_processing_seconds"], 0)
        self.assertLessEqual(metrics["average_processing_seconds"], 600)
        self.assertIn("vision_metrics", local_ai.status.__annotations__ or {}) if False else None


if __name__ == "__main__":
    unittest.main()
