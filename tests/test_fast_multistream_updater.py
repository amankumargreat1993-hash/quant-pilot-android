import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FastMultiStreamUpdaterTests(unittest.TestCase):
    def test_updater_preserves_runtime_and_model_cache(self):
        source = (ROOT / "UPDATE_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8")
        for protected in (
            '".env"', '".multi_stream_secret"', '".mt5_bridge_secret"',
            '".multi_stream_channels.json"', '".multi_stream_settings.json"',
            '"*.sqlite3"', '"*.db"', '".venv"',
        ):
            self.assertIn(protected, source)
        self.assertIn("Keep llama.cpp running", source)
        self.assertIn("QP_MAX_ACTIVE_STREAMS", source)

    def test_updater_reuses_existing_python_and_does_not_redownload_models(self):
        source = (ROOT / "UPDATE_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8")
        self.assertIn('backend\\.venv\\Scripts\\python.exe', source)
        self.assertNotIn("Invoke-WebRequest", source)
        self.assertNotIn("pip install", source)
        self.assertNotIn("hf_hub_download", source)

    def test_updater_pauses_watchdog_and_restarts_with_verified_health(self):
        source = (ROOT / "UPDATE_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8")
        self.assertIn("Stop-ScheduledTask", source)
        self.assertIn("register_autostart.ps1", source)
        self.assertIn("/api/health", source)
        self.assertIn("manual_trade_approval_required", source)

    def test_updater_creates_source_rollback_and_restores_on_terminating_failure(self):
        source = (ROOT / "UPDATE_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8")
        self.assertIn("function Restore-PreviousSource", source)
        self.assertIn("source rollback snapshot", source)
        self.assertIn("trap {", source)
        self.assertIn("/PURGE", source)
        self.assertIn("$script:UpdateBackupReady = $true", source)

    def test_batch_entry_point_calls_matching_powershell_updater(self):
        source = (ROOT / "UPDATE_QUANT_PILOT.bat").read_text(encoding="utf-8")
        self.assertIn("UPDATE_QUANT_PILOT_WINDOWS.ps1", source)
        self.assertIn("%~dp0", source)


if __name__ == "__main__":
    unittest.main()
