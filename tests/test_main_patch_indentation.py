"""Regression test for the in-place local provider branch in backend/main.py."""
from pathlib import Path
import importlib.util
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qp_windows_main_patcher", PACKAGE / "apply_windows_local_ai.py")
PATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(PATCHER)

MAIN_FIXTURE = '''from pathlib import Path
from dotenv import load_dotenv
from presenter_instruction_store import (init_store as init_presenter_store, record_instruction, get_instruction, list_instructions, claim_instruction, transition_instruction, recover_interrupted_executions)

@app.get("/api/health")
def health():
    return {"ok": True}


class ExecutionSettingsBody:
    pass


@app.post("/api/analyze-stream")
async def analyze_stream(body):
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
    base = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    if not gemini_key and not (base and key and model):
        return _safe_local_stream_assessment(body)
    system = "system"
    user_text = "user"
    try:
        async with httpx.AsyncClient(timeout=40) as client:
            if gemini_key:
                response = await client.post("https://example.invalid", json={})
                response.raise_for_status()
                raw = response.json().get("output_text")
                model_used = gemini_model
            else:
                response = await client.post(base + "/chat/completions", json={})
                response.raise_for_status()
                raw = response.json()["choices"][0]["message"]["content"]
                model_used = model
            text_out = str(raw or "").strip()
            data = json.loads(text_out)
        allowed = {"NO_TRADE", "WAIT", "REVIEW_SIGNAL"}
        return {"decision": data.get("decision"), "model": model_used, "allowed": allowed}
    except Exception as exc:
        fallback = _safe_local_stream_assessment(body)
        fallback["warning"] = f"AI review failed ({type(exc).__name__}). Showing safe local extraction only; do not trade from this result. Check model key, endpoint, model access and data connection."
        return fallback


@app.post("/api/analyze-clip")
async def analyze_clip(request):
    return {"ok": True}
'''


class MainPatchIndentationTests(unittest.TestCase):
    def test_local_provider_insertion_compiles_and_keeps_common_parser(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "main.py"
            path.write_text(MAIN_FIXTURE, encoding="utf-8")
            patched = PATCHER.patch_main(path)
        compile(patched, "main.py", "exec")
        route = patched[patched.index('@app.post("/api/analyze-stream")'):patched.index('@app.post("/api/analyze-clip")')]
        self.assertIn("use_local_ai = local_ai_enabled()", route)
        self.assertIn("if use_local_ai:", route)
        self.assertIn("elif gemini_key:", route)
        self.assertIn("text_out = str(raw or \"\").strip()", route)
        self.assertIn("data = json.loads(text_out)", route)
        self.assertIn("allowed = {\"NO_TRADE\", \"WAIT\", \"REVIEW_SIGNAL\"}", route)
        self.assertEqual(route.count("if use_local_ai:"), 1)

    def test_patch_does_not_reindent_existing_async_client_block(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "main.py"
            path.write_text(MAIN_FIXTURE, encoding="utf-8")
            patched = PATCHER.patch_main(path)
        self.assertIn("        async with httpx.AsyncClient(timeout=40) as client:", patched)
        self.assertIn("            if use_local_ai:\n                raw = await ollama_chat_json", patched)


if __name__ == "__main__":
    unittest.main()
