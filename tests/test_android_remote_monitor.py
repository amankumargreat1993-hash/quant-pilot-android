import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android_native_capture"


class AndroidRemoteMonitorSourceTests(unittest.TestCase):
    def test_manifest_has_network_access_but_no_screen_capture_service(self):
        manifest = (ANDROID / "app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn('android.permission.INTERNET', manifest)
        self.assertNotIn('FOREGROUND_SERVICE_MEDIA_PROJECTION', manifest)
        self.assertNotIn('CaptureService', manifest)

    def test_activity_is_a_webview_remote_monitor(self):
        source = (ANDROID / "app/src/main/java/ai/amankumar/quantpilot/MainActivity.java").read_text(encoding="utf-8")
        self.assertIn('new WebView(this)', source)
        self.assertIn('serverBase + "/"', source)
        self.assertIn('isPrivateHost', source)
        self.assertNotIn('MediaProjectionManager', source)

    def test_ci_build_artifact_is_named_for_remote_monitor(self):
        workflow = (ROOT / ".github/workflows/build-native-apk.yml").read_text(encoding="utf-8")
        self.assertIn('Build QUANT PILOT Android remote-monitor APK', workflow)
        self.assertIn('QUANT_PILOT_ANDROID_REMOTE_MONITOR_APK', workflow)

    def test_phone_launcher_restricts_firewall_to_private_lan(self):
        launcher = (ROOT / "scripts/start_windows_phone.ps1").read_text(encoding="utf-8")
        self.assertIn("-RemoteAddress LocalSubnet -Profile Private", launcher)
        self.assertNotIn("0.0.0.0/0", launcher)


if __name__ == "__main__":
    unittest.main()
