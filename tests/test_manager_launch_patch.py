"""Regression tests for the current manager worker-spawn layout and safe unique-anchor replacement."""
from pathlib import Path
import importlib.util
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qp_windows_patcher", PACKAGE / "apply_windows_local_ai.py")
PATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(PATCHER)


MANAGER_FIXTURE = '''"""Bounded multi-livestream manager with isolated per-channel state.

Supports 50 saved YouTube channels and up to 8 concurrent worker sessions.
The default active limit is 4; the hard cap protects Android/Termux resources,
network bandwidth and provider rate limits.
"""
import os, subprocess, signal, time
from pathlib import Path
MAX_ACTIVE_STREAMS = 8

def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _is_ingest_pid(pid: int) -> bool:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\\0", b" ").decode("utf-8", "replace")
        return "stream_ingest.py" in raw
    except OSError:
        return False


def _active_limit():
    pass

def _active_count():
    count = 0
    for item in _SESSIONS.values():
        proc = item.get("process")
        if proc is not None and proc.poll() is None:
            count += 1
        elif item.get("pid") and _pid_alive(int(item["pid"])):
            count += 1
    return count

async def start_stream():
        existing = _SESSIONS.get(instance_id)
        if existing:
            proc = existing.get("process")
            if (proc is not None and proc.poll() is None) or (existing.get("pid") and _pid_alive(int(existing["pid"]))):
                return {"ok": True, "already_running": True}
        active, limit = _active_count(), _active_limit()
        if active >= limit:
            raise HTTPException(429, f"Active stream limit reached ({active}/{limit}). The hard active-worker maximum is 8; raise it gradually only when your device and Gemini quota can sustain it.")
        log_path = ROOT / f".multi_stream_{instance_id}.log"
        command = ["python", "stream_ingest.py"]
        fps = os.getenv("QP_MULTI_STREAM_FPS", "1")
        env = os.environ.copy()
        env["QP_STREAM_INTERNAL_TOKEN"] = STREAM_INTERNAL_TOKEN
        try:
            with log_path.open("ab") as log_file:
                proc = subprocess.Popen(
                    command, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                    stdout=log_file, stderr=subprocess.STDOUT, env=env,
                    start_new_session = True
                )
        except OSError as exc:
            raise HTTPException(500, f"Could not start stream worker: {type(exc).__name__}: {exc}")
        item = {}

def _stop_instance(instance_id: str):
    item = _SESSIONS.get(instance_id)
    if not item:
        raise HTTPException(404, "Stream instance not found.")
    proc = item.get("process")
    try:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        elif item.get("pid"):
            pid = int(item["pid"])
            if _pid_alive(pid) and _is_ingest_pid(pid):
                os.kill(pid, signal.SIGTERM)
                for _ in range(20):
                    if not _pid_alive(pid):
                        break
                    time.sleep(0.1)
                if _pid_alive(pid) and _is_ingest_pid(pid):
                    os.kill(pid, signal.SIGKILL)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        item["last_error"] = "Worker stop signal could not be confirmed."
'''


class WorkerLaunchPatchTests(unittest.TestCase):
    def test_unique_launch_patch_handles_multiline_popen_without_parsing_module(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "multi_stream_manager.py"
            path.write_text(MANAGER_FIXTURE, encoding="utf-8")
            patched = PATCHER.patch_manager(path)
        self.assertIn('"creationflags"', patched)
        self.assertEqual(patched.count("proc = subprocess.Popen("), 1,
                         "worker launch must survive process-stop patching")
        self.assertIn("already_running", patched)
        self.assertIn('"start_new_session": True', patched)
        self.assertNotIn("start_new_session = True", patched)
        self.assertIn("taskkill.exe", patched)
        self.assertIn("MAX_ACTIVE_STREAMS = 1", patched)
        compile(patched, "multi_stream_manager.py", "exec")

    def test_existing_worker_guard_cannot_consume_worker_launch(self):
        # Mirrors the repository: start_stream has a nested proc guard and
        # _active_count/_stop_instance contain a later `elif item.get("pid")`.
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "multi_stream_manager.py"
            path.write_text(MANAGER_FIXTURE, encoding="utf-8")
            patched = PATCHER.patch_manager(path)
        self.assertIn("proc = subprocess.Popen(", patched)
        self.assertIn('**({"creationflags"', patched)
        compile(patched, "multi_stream_manager.py", "exec")

    def test_duplicate_launch_anchor_anywhere_fails_closed(self):
        # Current repository source has exactly one worker launch argument.
        # A second occurrence means the patcher must stop rather than guess.
        fixture = MANAGER_FIXTURE.replace(
            "async def start_stream():",
            "def unrelated_helper():\n    subprocess.Popen(command, start_new_session=True)\n\nasync def start_stream():",
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "multi_stream_manager.py"
            path.write_text(fixture, encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "found 2"):
                PATCHER.patch_manager(path)

    def test_multiple_start_stream_popen_calls_fail_closed(self):
        fixture = MANAGER_FIXTURE.replace(
            '                )\n        except OSError as exc:',
            '                )\n                subprocess.Popen(command, start_new_session=True)\n        except OSError as exc:',
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "multi_stream_manager.py"
            path.write_text(fixture, encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "found 2"):
                PATCHER.patch_manager(path)


if __name__ == "__main__":
    unittest.main()
