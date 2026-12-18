import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import apply_youtube_live_search as patcher


class YouTubeDiscoveryPatchTests(unittest.TestCase):
    def test_lifespan_adds_and_cancels_backend_owned_scheduler(self):
        source = '''@asynccontextmanager\nasync def lifespan(app):\n    init_db()\n    recover_interrupted_executions(DB_PATH)\n    yield\n    try:\n        if ticker:\n            ticker.close()\n    except Exception:\n        pass\n'''
        result = patcher.patch_backend_lifespan(source)
        self.assertIn('asyncio.create_task(discovery_scheduler_loop()', result)
        self.assertIn('await asyncio.gather(discovery_task', result)
        self.assertEqual(patcher.patch_backend_lifespan(result), result)

    def test_auto_discovery_launches_exact_video_without_overwriting_channel(self):
        source = '''    url = str(body.get("url") or channel.get("url") or "").strip()
    item = {
            "last_error": "", "log_file": log_path.name,
        }
    if url != channel.get("url"):
        _save_override(dict(channel, url=url))
'''
        result = patcher.patch_manager_exact_discovery_video(source)
        self.assertIn('auto_discovery = body.get("auto_discovery") is True', result)
        self.assertIn('"auto_discovery_video_id": str(body.get("auto_discovery_video_id") or "")', result)
        self.assertIn('if url != channel.get("url") and not auto_discovery:', result)
        self.assertEqual(patcher.patch_manager_exact_discovery_video(result), result)

    def test_routes_are_idempotently_installed(self):
        source = 'router = APIRouter()\n\n@router.get("/catalog")\ndef get_catalog():\n    return {}\n'
        result = patcher.patch_discovery_routes(source)
        self.assertIn('/discovery/status', result)
        self.assertIn('/discovery/custom-query', result)
        self.assertIn('/discovery/scan-now', result)
        self.assertEqual(patcher.patch_discovery_routes(result), result)

    def test_existing_old_panel_gets_scheduler_status_surface(self):
        source = '<div id="youtubeLiveSearch"></div><div id="youtubeLiveResults"></div>'
        result = patcher.inject_live_search_panel(source, "SHOULD NOT DUPLICATE")
        self.assertIn('id="youtubeAutoDiscoveryState"', result)
        self.assertEqual(result.count('id="youtubeLiveSearch"'), 1)

    def test_new_panel_injected_once(self):
        source = '    <div class="grid2 compact-grid">\n      <div><label for="multiMarket">'
        result = patcher.inject_live_search_panel(source, '<div id="youtubeLiveSearch"></div>')
        self.assertIn('id="youtubeLiveSearch"', result)


if __name__ == "__main__":
    unittest.main()
