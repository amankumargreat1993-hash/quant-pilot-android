from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "INSTALL_QUANT_PILOT_WINDOWS.ps1"


class PythonDiscoveryInstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = INSTALLER.read_text(encoding="utf-8-sig")

    def test_localappdata_python312_is_checked_before_launcher(self):
        direct = self.source.index('Programs\\Python\\Python312\\python.exe')
        launcher = self.source.index('Get-Command py.exe')
        self.assertLess(direct, launcher)

    def test_uses_actual_executable_probe_with_supported_versions(self):
        self.assertIn('function Test-PythonExecutable', self.source)
        self.assertIn('$version -notin @("3.11", "3.12")', self.source)
        self.assertIn('print(sys.executable)', self.source)

    def test_launcher_stderr_is_redirected_not_emitted_into_powershell_error_stream(self):
        self.assertIn('-RedirectStandardOutput $probeOut -RedirectStandardError $probeErr', self.source)
        self.assertNotIn('& py -$Version', self.source)

    def test_missing_python_triggers_official_installer_fallback(self):
        self.assertIn('python-3.12.10-amd64.exe', self.source)
        self.assertIn('https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe', self.source)
        self.assertIn('Test-PythonExecutable $expectedPython', self.source)


if __name__ == "__main__":
    unittest.main()
