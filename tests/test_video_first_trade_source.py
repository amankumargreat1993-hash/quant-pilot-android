"""Regression tests for channel provenance, visual-first entry and trade history UI."""
from pathlib import Path
import importlib.util
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qp_windows_ai_patch_video_first", PACKAGE / "apply_windows_local_ai.py")
PATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(PATCHER)

MAIN_FIXTURE = '''
class StreamAnalysisBody(BaseModel):
    capture_source: str = Field(default="ANDROID_SCREEN", pattern="^(ANDROID_SCREEN|YOUTUBE_DIRECT_STREAM)$")

async def process_presenter_segment(*, session_id, transcript, metadata):
    try:
        candidate = await extract_presenter_command(
            transcript=transcript, market_type=market_type, expected_asset=expected_asset,
            session_id=session_id, source_segment_id=source_segment_id,
            received_at_unix_ms=received_at_ms, api_key=api_key, model=model,
        )
        validated = validate_presenter_command(
            candidate, transcript=transcript, session_id=session_id,
            source_segment_id=source_segment_id, source_timestamp=received_at,
            market_type=market_type, expected_asset=expected_asset,
        )
        if command_type == "ENTRY":
            body = StreamAnalysisBody(
                transcript=transcript, underlying=str(validated["underlying"]),
                source_asset=str(validated["source_asset"]), capture_source="YOUTUBE_DIRECT_STREAM",
            )
    except Exception:
        candidate = {}


def account_summary():
    rows = all_rows("SELECT * FROM trades")
    return {"capital": capital, "balance": capital + realised, "realised_pnl": realised,
            "unrealised_pnl": unrealised, "equity": capital + realised + unrealised,
            "max_risk_per_trade": MAX_RISK}

async def analyze_stream(body):
    try:
        async with httpx.AsyncClient(timeout=40) as client:
            if use_local_ai:
                raw = await ollama_chat_json(system, user_text, body.screenshot_data_url)
    except Exception:
        raw = "{}"


def auto_execute_demo_stream(signal, confidence, body, missing_fields, contradictions, instruction_id):
    try:
        paper = OpenPaperBody(
            manual_ltp=quote, reason=f"PRESENTER_INSTRUCTION:{instruction_id} · validated current presenter call",
        )
    except Exception:
        return {"skipped": "fixture"}
'''


class VideoFirstTradeSourceTests(unittest.TestCase):
    def test_video_gate_channel_provenance_and_event_history_compile(self):
        patched = PATCHER.patch_video_first_trade_source(MAIN_FIXTURE)
        compile(patched, "patched_main_fixture.py", "exec")
        self.assertIn("No fresh high-confidence REVIEW_SIGNAL chart", patched)
        self.assertIn("Audio/chart mismatch", patched)
        self.assertIn("CHANNEL:{body.channel_name or", patched)
        self.assertIn("STREAM_ID:{instruction.get('session_id')", patched)
        self.assertIn('trade["lifecycle_events"]', patched)
        self.assertIn("channel_name: str | None", patched)
        self.assertIn("visual_context", patched)
        self.assertIn('visual_asset = parsed_visual.get("underlying") if market_type == "NSE_OPTIONS" else parsed_visual.get("symbol")', patched)
        self.assertIn('if market_type == "NSE_OPTIONS" else {"symbol":"symbol"', patched)

    def test_patch_is_idempotent(self):
        first = PATCHER.patch_video_first_trade_source(MAIN_FIXTURE)
        second = PATCHER.patch_video_first_trade_source(first)
        self.assertEqual(first, second)

    def test_dashboard_shows_channel_and_trailing_history(self):
        js = '''function renderTrades(rows){\n  $('positions').innerHTML='';\n}\nwindow.closePaper='''
        patched = PATCHER.patch_trade_journal_ui(js)
        self.assertIn("Source channel", patched)
        self.assertIn("sourceUrlOf", patched)
        self.assertIn("CHANNEL_URL", patched)
        self.assertIn("STREAM_ID", patched)
        self.assertIn("Initial SL", patched)
        self.assertIn("Management history", patched)
        self.assertIn("MODIFY_SL", patched)
        self.assertIn("new_stop_loss", patched)
        self.assertEqual(PATCHER.patch_trade_journal_ui(patched), patched)


if __name__ == "__main__":
    unittest.main()
