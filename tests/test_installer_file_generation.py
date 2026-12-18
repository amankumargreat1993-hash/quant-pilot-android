"""Regression test for generating Windows launcher files without undefined constants."""
from pathlib import Path
import importlib.util
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qp_windows_file_writer", PACKAGE / "apply_windows_local_ai.py")
PATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(PATCHER)


class InstallerFileGenerationTests(unittest.TestCase):
    def test_write_windows_files_does_not_reference_missing_install_batch_constant(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "INSTALL_QUANT_PILOT.bat").write_text("@echo off\necho installer\n", encoding="utf-8")
            PATCHER.write_windows_files(root)
            self.assertEqual((root / "INSTALL_QUANT_PILOT.bat").read_text(encoding="utf-8"), "@echo off\necho installer\n")
            self.assertTrue((root / "START_QUANT_PILOT.bat").is_file())
            self.assertTrue((root / "STOP_QUANT_PILOT.bat").is_file())
            self.assertTrue((root / "scripts" / "start_windows.ps1").is_file())
            self.assertTrue((root / "scripts" / "stop_windows.ps1").is_file())

    def test_env_example_has_one_canonical_low_resource_block(self):
        with tempfile.TemporaryDirectory() as td:
            env = Path(td) / ".env.example"
            env.write_text("QP_MAX_ACTIVE_STREAMS=4\nQP_MULTI_REVIEW_SECONDS=15\nOLD_SETTING=yes\n", encoding="utf-8")
            result = PATCHER.patch_env_example(env)
            self.assertEqual(result.count("QP_MAX_ACTIVE_STREAMS="), 1)
            self.assertEqual(result.count("QP_MULTI_REVIEW_SECONDS="), 1)
            self.assertIn("QP_MAX_ACTIVE_STREAMS=10", result)
            self.assertIn("QP_MULTI_REVIEW_SECONDS=12", result)
            self.assertIn("QP_MULTI_MAX_SIDE=854", result)
            self.assertIn("QP_WHISPER_CPU_THREADS=1", result)
            self.assertIn("OLD_SETTING=yes", result)

    def test_start_launcher_uses_the_logon_watchdog_registration_script(self):
        self.assertIn('register_autostart.ps1', PATCHER.START_BATCH)
        self.assertNotIn('Get-ScheduledTask -TaskName', PATCHER.START_BATCH)
        self.assertIn('QP_WHISPER_CPU_THREADS = "1"', PATCHER.START_WINDOWS)
        self.assertIn('--app-dir "$Backend"', PATCHER.START_WINDOWS)

    def test_start_windows_powershell_script_contains_no_appended_batch_installer(self):
        # A malformed adjacent raw-string literal once concatenated the
        # INSTALL_QUANT_PILOT.bat body onto START_WINDOWS, making the .ps1
        # unparsable at its final lines. Keep launcher languages isolated.
        self.assertNotIn('@echo off', PATCHER.START_WINDOWS.lower())
        self.assertNotIn('setlocal', PATCHER.START_WINDOWS.lower())
        self.assertNotIn('if not "%qp_exit%"', PATCHER.START_WINDOWS.lower())
        self.assertNotIn('INSTALL_QUANT_PILOT_WINDOWS.ps1', PATCHER.START_WINDOWS)
        self.assertTrue(PATCHER.START_WINDOWS.rstrip().endswith('finally { Pop-Location }'))
        self.assertTrue(PATCHER.START_BATCH.lstrip().startswith('@echo off'))
        shipped = (PACKAGE / 'scripts' / 'start_windows.ps1').read_text(encoding='utf-8')
        self.assertNotIn('@echo off', shipped.lower())
        self.assertNotIn('setlocal', shipped.lower())
        self.assertEqual(shipped, PATCHER.START_WINDOWS)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            PATCHER.write_windows_files(root)
            generated = (root / 'scripts' / 'start_windows.ps1').read_text(encoding='utf-8')
            self.assertEqual(generated, PATCHER.START_WINDOWS)
            self.assertNotIn('@echo off', generated.lower())

    def test_start_launcher_reuses_an_existing_quant_pilot_backend(self):
        source = PATCHER.START_WINDOWS
        self.assertIn('http://127.0.0.1:8000/api/health', source)
        self.assertIn('6.0.0-auto-execution*', source)
        self.assertIn('manual_trade_approval_required', source)
        self.assertIn('$reuseExistingBackend = $true', source)
        self.assertIn('QUANT PILOT is already running on port 8000', source)
        self.assertIn('Start-Process -FilePath "http://127.0.0.1:8000"', source)
        self.assertIn('if ($reuseExistingBackend)', source)
        self.assertTrue(source.index('$existingListener =') < source.index('http://127.0.0.1:8000/api/health'))
        self.assertNotIn('taskkill.exe', source.lower())
        self.assertNotIn('Stop-Process', source)
        shipped = (PACKAGE / 'scripts' / 'start_windows.ps1').read_text(encoding='utf-8')
        self.assertEqual(shipped, source)

    def test_start_launcher_refuses_unknown_port_owner_without_terminating_it(self):
        source = PATCHER.START_WINDOWS
        self.assertIn('did not identify itself as this QUANT PILOT build', source)
        self.assertIn('Get-CimInstance Win32_Process', source)
        self.assertIn('No process was terminated', source)
        self.assertIn('Local llama.cpp vision model is not ready', source)

    def test_watchdog_restarts_only_project_processes_and_stop_scopes_llama_path(self):
        watchdog = (PACKAGE / "scripts" / "watchdog_windows.ps1").read_text(encoding="utf-8")
        stopper = (PACKAGE / "scripts" / "stop_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("ExecutablePath -ieq $LlamaExe", watchdog)
        self.assertIn("CommandLine -match [regex]::Escape($Model)", watchdog)
        self.assertIn("$cmd -match [regex]::Escape($Backend)", watchdog)
        self.assertIn("--app-dir", watchdog)
        self.assertIn("$exe -ieq $expectedLlama", stopper)
        self.assertIn("Other applications were left running", stopper)

    def test_dashboard_polling_is_reduced_for_cpu_bound_pc(self):
        source = (PACKAGE / "apply_windows_local_ai.py").read_text(encoding="utf-8")
        self.assertIn("window.setInterval(refreshAll,5000);", source)
        self.assertIn("window.setInterval(refresh, 4000);", source)
        self.assertIn("window.setInterval(refreshPresenterInstructions, 5000);", source)

    def test_no_undefined_install_batch_identifier_remains(self):
        source = (PACKAGE / "apply_windows_local_ai.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"write_text\(INSTALL_BATCH")

    def test_patcher_copy_list_includes_its_new_regression_test(self):
        source = (PACKAGE / "apply_windows_local_ai.py").read_text(encoding="utf-8")
        self.assertIn('("tests/test_installer_file_generation.py", "tests/test_installer_file_generation.py")', source)
        self.assertTrue((PACKAGE / "INSTALL_QUANT_PILOT.bat").is_file())
        self.assertTrue((PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").is_file())


    def test_model_downloader_stderr_is_captured_without_native_command_error(self):
        source = (PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Start-Process -FilePath $VenvPython -ArgumentList $modelArguments", source)
        self.assertIn("-RedirectStandardOutput $ModelStdout", source)
        self.assertIn("-RedirectStandardError $ModelStderr", source)
        self.assertIn("$modelExitCode = [int]$modelProcess.ExitCode", source)
        self.assertIn("warnings are not failures", source)
        self.assertNotIn("& $VenvPython $ModelDownloader --destination $modelDir 2>&1 | Tee-Object", source)
        self.assertIn("Partial cache is preserved", source)

    def test_windows_installer_persists_full_test_failure_diagnostics(self):
        source = (PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8")
        self.assertIn('Join-Path $env:LOCALAPPDATA "QUANT-PILOT\\logs"', source)
        self.assertIn('windows-unit-tests.txt', source)
        self.assertIn('Start-Process -FilePath $VenvPython', source)
        self.assertIn('-RedirectStandardOutput $UnitTestStdout', source)
        self.assertIn('-RedirectStandardError $UnitTestStderr', source)
        self.assertIn('$UnitTestExitCode = [int]$testProcess.ExitCode', source)
        self.assertIn('[IO.File]::WriteAllText($UnitTestLog', source)
        self.assertIn('Full diagnostic output: $UnitTestLog', source)
        self.assertNotIn('& $VenvPython -m unittest discover -s tests -v 2>&1', source)
        self.assertNotIn('Tee-Object -FilePath $UnitTestLog', source)

    def test_unittest_stderr_is_diagnostic_only_and_exit_code_controls_setup(self):
        source = (PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8-sig")
        block = source.split("# Validate before committing/pushing.", 1)[1]
        self.assertIn("$UnitTestExitCode = [int]$testProcess.ExitCode", block)
        self.assertIn("if ($UnitTestExitCode -ne 0)", block)
        self.assertIn("===== STDERR (unittest verbose output normally appears here) =====", block)
        self.assertNotIn("if ($UnitTestStderrText", block)
        self.assertNotIn("if ($UnitTestCombinedText", block)
        self.assertIn("-RedirectStandardError $UnitTestStderr", block)
        self.assertIn("$UnitTestLines = @($UnitTestCombinedText -split '\\r?\\n')", block)
        self.assertIn("Full test diagnostics: $UnitTestLog", block)


    def test_retry_installer_reuses_existing_checkout_and_python_venv(self):
        source = (PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Reusing existing Git checkout and Python environment", source)
        self.assertIn("git -C $Repo fetch --depth=1 origin main", source)
        self.assertIn("git -C $Repo reset --mixed FETCH_HEAD", source)
        self.assertNotIn("git -C $Repo clean -fd", source)
        self.assertIn('".venv"', source)
        self.assertIn("Backend dependencies already match; skipping pip installation.", source)
        self.assertNotIn("-m pip install --upgrade pip", source)
        self.assertIn("$dependencyProcess = Start-Process -FilePath $VenvPython", source)
        self.assertIn("$whisperProcess = Start-Process -FilePath $VenvPython", source)
        self.assertIn('"backend\\.env"', source)
        self.assertIn('$RepoBackup $relative', source)

    def test_cached_qwen_gguf_bundle_skips_huggingface_downloader(self):
        source = (PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("function Test-GgufCache", source)
        self.assertIn("Qwen3-VL model and mmproj cache verified locally; skipping model downloader.", source)
        self.assertIn("$modelsCached = (Test-GgufCache $modelFile 800000000) -and (Test-GgufCache $mmprojFile 300000000)", source)
        self.assertIn("Hugging Face downloader and Xet accelerator already installed.", source)
        self.assertNotIn('pip install --upgrade "huggingface_hub[hf_xet]"', source)

    def test_installer_normalizes_changed_whitespace_before_strict_git_check(self):
        source = (PACKAGE / "INSTALL_QUANT_PILOT_WINDOWS.ps1").read_text(encoding="utf-8-sig")
        normalize = source.index("$WhitespaceNormalizer = Join-Path $Repo")
        stage = source.index("git add -A", normalize)
        strict_check = source.index("git diff --cached --check", stage)
        self.assertLess(normalize, stage)
        self.assertLess(stage, strict_check)
        self.assertIn("preserves Markdown hard breaks as <br>", source)
        self.assertIn("*.py text eol=lf", (PACKAGE / ".gitattributes").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
