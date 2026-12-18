#!/usr/bin/env python3
"""Install safe YouTube current-LIVE discovery into the QUANT PILOT dashboard."""
from __future__ import annotations
import argparse
import datetime as dt
import shutil
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent

PRESETS = [
    "NIFTY BANKNIFTY OPTION BUYING LIVE",
    "NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE",
    "GOLD BTCUSD TRADING LIVE",
    "FOREX GOLD BTCUSD TRADING LIVE",
]


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Expected one {label} anchor; found {count}; no files written.")
    return source.replace(old, new, 1)


def inject_live_search_panel(index: str, search_html: str) -> str:
    """Insert or upgrade the YouTube panel without duplicating it on reruns."""
    if 'id="youtubeLiveSearch"' in index:
        if 'id="youtubeAutoDiscoveryState"' not in index:
            marker = 'id="youtubeLiveResults"'
            pos = index.find(marker)
            if pos < 0:
                # Older minimal test/deployment panels may not expose a results
                # container. Preserve them idempotently rather than corrupt HTML.
                return index
            close = index.find("</div>", pos)
            if close < 0:
                return index
            status = "\n      <div class=\"section-head\"><h3>Automatic discovery · every 15 minutes</h3></div>\n      <div id=\"youtubeAutoDiscoveryState\" class=\"multi-stream-list\" aria-live=\"polite\"><div class=\"hint\">The backend scheduler runs independently of this dashboard.</div></div>"
            index = index[:close + 6] + status + index[close + 6:]
        return index
    anchor = '    <div class="grid2 compact-grid">\n      <div><label for="multiMarket">'
    count = index.count(anchor)
    if count != 1:
        raise RuntimeError(f"Expected exactly one multi-channel controls anchor, found {count}; no files written.")
    return index.replace(anchor, search_html + anchor, 1)



def patch_backend_lifespan(source: str) -> str:
    if "discovery_scheduler_loop" in source:
        return source
    startup = "    recover_interrupted_executions(DB_PATH)\n"
    if source.count(startup) != 1:
        raise RuntimeError(f"Expected one backend lifespan recovery anchor, found {source.count(startup)}; no files written.")
    source = source.replace(startup, startup +
        "    from youtube_live_scheduler import discovery_scheduler_loop\n"
        "    discovery_task = asyncio.create_task(discovery_scheduler_loop(), name=\"youtube-live-discovery\")\n", 1)
    shutdown = "    yield\n    try:\n        if ticker:\n"
    if source.count(shutdown) != 1:
        raise RuntimeError(f"Expected one backend lifespan shutdown anchor, found {source.count(shutdown)}; no files written.")
    return source.replace(shutdown,
        "    yield\n    discovery_task.cancel()\n    await asyncio.gather(discovery_task, return_exceptions=True)\n    try:\n        if ticker:\n", 1)


def patch_manager_exact_discovery_video(manager: str) -> str:
    """Launch auto-discovered workers against the exact verified video ID.

    Keep the stable channel URL in separate metadata and do not overwrite a
    user's saved channel URL with a one-off video URL.
    """
    if '"auto_discovery_video_id": str(body.get("auto_discovery_video_id") or "")' in manager:
        return manager
    manager = replace_once(
        manager,
        '    url = str(body.get("url") or channel.get("url") or "").strip()\n',
        '    url = str(body.get("url") or channel.get("url") or "").strip()\n'
        '    auto_discovery = body.get("auto_discovery") is True\n',
        "manager auto-discovery flag",
    )
    manager = replace_once(
        manager,
        '            "last_error": "", "log_file": log_path.name,\n',
        '            "last_error": "", "log_file": log_path.name,\n'
        '            "auto_discovery": auto_discovery,\n'
        '            "auto_discovery_video_id": str(body.get("auto_discovery_video_id") or ""),\n'
        '            "auto_discovery_video_url": str(body.get("auto_discovery_video_url") or ""),\n'
        '            "auto_discovery_channel_url": str(body.get("auto_discovery_channel_url") or channel.get("url") or ""),\n',
        "manager auto-discovery provenance fields",
    )
    manager = replace_once(
        manager,
        '    if url != channel.get("url"):\n',
        '    if url != channel.get("url") and not auto_discovery:\n',
        "avoid saving one-off discovered video URL over stable channel URL",
    )
    return manager


def patch_discovery_routes(manager: str) -> str:
    if "def youtube_discovery_status()" in manager:
        return manager
    routes = '''\n\n@router.get("/discovery/status")\ndef youtube_discovery_status():\n    from youtube_live_scheduler import get_discovery_state\n    state = get_discovery_state()\n    state["catalog_count"] = len(_all_channels())\n    state["active_count"] = _active_count()\n    state["active_limit"] = _active_limit()\n    return state\n\n\n@router.post("/discovery/custom-query")\nasync def youtube_discovery_custom_query(request: Request):\n    try:\n        body = await request.json()\n    except Exception:\n        raise HTTPException(400, "Expected a JSON object with a custom search query.")\n    if not isinstance(body, dict):\n        raise HTTPException(400, "Expected a JSON object with a custom search query.")\n    from youtube_live_scheduler import set_custom_query\n    try:\n        return set_custom_query(str(body.get("query") or ""))\n    except ValueError as exc:\n        raise HTTPException(422, str(exc))\n\n\n@router.post("/discovery/scan-now")\nasync def youtube_discovery_scan_now():\n    from youtube_live_scheduler import scan_once\n    return await scan_once()\n'''
    anchor = '\n@router.get("/catalog")\n'
    if manager.count(anchor) != 1:
        raise RuntimeError(f"Expected one manager catalog route anchor, found {manager.count(anchor)}; no files written.")
    return manager.replace(anchor, routes + anchor, 1)


def patch_manual_stop_controls(js: str) -> str:
    """Show Stop only for a live worker; show Retry for dead/error workers."""
    old_status = "  const activeStatus = item => item && !['STOPPED','ERROR'].includes(item.status) && item.pid_alive;\n"
    new_status = (old_status +
        "  const stoppableStatus = item => Boolean(item && item.pid_alive);\n"
        "  const retryableStatus = item => !stoppableStatus(item) && (!item || ['STOPPED','ERROR','ENDED'].includes(item.status));\n")
    if "const retryableStatus = item =>" not in js:
        if js.count(old_status) != 1:
            raise RuntimeError("Expected one activeStatus declaration for per-stream Stop/Retry controls.")
        js = js.replace(old_status, new_status, 1)

    old_actions = """    if (active) actions.appendChild(button('Stop', 'danger', 'stop', {streamId:item.stream_id}));
    if (active && item?.frame_found) actions.appendChild(button(state.expandedFrames.has(item.stream_id) ? 'Hide frame' : 'Show frame', 'secondary', 'frame', {streamId:item.stream_id}));
    else actions.appendChild(button(url ? 'Start' : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));
"""
    new_actions = """    if (stoppableStatus(item)) actions.appendChild(button('Stop livestream', 'danger', 'stop', {streamId:item.stream_id}));
    if (active && item?.frame_found) actions.appendChild(button(state.expandedFrames.has(item.stream_id) ? 'Hide frame' : 'Show frame', 'secondary', 'frame', {streamId:item.stream_id}));
    else if (retryableStatus(item)) actions.appendChild(button(url ? (item?.status === 'ERROR' ? 'Retry stream' : 'Start') : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));
"""
    if old_actions in js:
        js = js.replace(old_actions, new_actions, 1)
    elif new_actions not in js:
        raise RuntimeError("Expected the exact per-channel Start/Stop action block for safe retry controls.")

    if "button('Stop livestream', 'danger', 'stop'" not in js or "Retry stream" not in js or "api(`/api/multi-streams/instances/${encodeURIComponent(control.dataset.streamId)}/stop`" not in js:
        raise RuntimeError("Per-stream Stop/Retry controls are not connected to the instance stop API.")
    js = js.replace(
        "/* Isolated dashboard controls for up to 50 saved channels and 8 active stream instances. */",
        "/* Isolated dashboard controls for up to 50 saved channels and adaptive concurrent stream instances. */",
        1,
    )
    return js

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.repo.resolve()
    backend = root / "backend"
    helper_path = backend / "youtube_channels.py"
    manager_path = backend / "multi_stream_manager.py"
    index_path = backend / "static" / "index.html"
    js_path = backend / "static" / "multi-streams.js"
    readme_path = root / "README.md"
    main_path = backend / "main.py"
    scheduler_package_path = PACKAGE / "youtube_live_scheduler.py"
    required = [helper_path, manager_path, index_path, js_path, readme_path, main_path, scheduler_package_path]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise SystemExit("Missing expected QUANT PILOT files: " + ", ".join(missing))

    helper = (PACKAGE / "youtube_channels.py").read_text(encoding="utf-8")
    if "async def search_live_streams(" not in helper or "ytsearch15:" not in helper or "--flat-playlist" in helper[helper.find("async def search_live_streams("):]:
        raise RuntimeError("Package youtube_channels.py must contain full-metadata ytsearch15 live validation.")

    manager = manager_path.read_text(encoding="utf-8")
    manager = patch_manager_exact_discovery_video(manager)
    manager = patch_discovery_routes(manager)
    main_source = patch_backend_lifespan(main_path.read_text(encoding="utf-8"))
    if "from youtube_channels import search_live_streams" not in manager:
        manager = replace_once(
            manager,
            "from fastapi.responses import Response\n",
            "from fastapi.responses import Response\nfrom youtube_channels import search_live_streams\n",
            "live search helper import",
        )
    endpoint = r'''

@router.post("/search-live")
async def search_live_endpoint(request: Request):
    """Find currently broadcasting public YouTube videos for an operator query."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Expected a JSON object with a search query.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object with a search query.")
    query = str(body.get("query") or "").strip()
    try:
        results = await search_live_streams(query, body.get("limit", 10))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))
    return {"ok": True, "query": " ".join(query.split()), "count": len(results),
            "results": results, "live_only": True}
'''
    if 'async def search_live_endpoint(request: Request)' not in manager:
        manager = replace_once(manager, '\n@router.get("/catalog")\n', endpoint + '\n@router.get("/catalog")\n', "live-search API endpoint")

    index = index_path.read_text(encoding="utf-8")
    search_html = '''    <div class="multi-live-search">
      <div class="section-head"><div><h3>Find current YouTube livestreams</h3><div class="hint">Live-only search · choose a preset or enter your own query</div></div></div>
      <div class="grid2 compact-grid">
        <div><label for="youtubeLivePreset">Search preset</label><select id="youtubeLivePreset">
          <option value="NIFTY BANKNIFTY OPTION BUYING LIVE">NIFTY BANKNIFTY OPTION BUYING LIVE</option>
          <option value="NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE">NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE</option>
          <option value="GOLD BTCUSD TRADING LIVE">GOLD BTCUSD TRADING LIVE</option>
          <option value="FOREX GOLD BTCUSD TRADING LIVE">FOREX GOLD BTCUSD TRADING LIVE</option>
          <option value="__custom__">Custom query…</option>
        </select></div>
        <div><label for="youtubeLiveQuery">YouTube search query</label><input id="youtubeLiveQuery" maxlength="160" value="NIFTY BANKNIFTY OPTION BUYING LIVE" placeholder="Type any YouTube live search"></div>
      </div>
      <button id="youtubeLiveSearch" class="secondary full" type="button">Search current LIVE videos</button>
      <div id="youtubeLiveResults" class="multi-stream-list" aria-live="polite"><div class="hint">Search to discover currently active public broadcasts. Old videos are not returned as live.</div></div>
      <div class="section-head"><h3>Automatic discovery · every 15 minutes</h3></div>
      <div id="youtubeAutoDiscoveryState" class="multi-stream-list" aria-live="polite"><div class="hint">The backend scheduler runs independently of this dashboard.</div></div>
    </div>
'''
    index = inject_live_search_panel(index, search_html)

    js = patch_manual_stop_controls(js_path.read_text(encoding="utf-8"))
    if "async function searchCurrentLives()" not in js:
        js = js.rsplit("})();", 1)[0] + r'''

  // Live YouTube discovery: only API-verified current public lives are rendered.
  const liveSearchPresets = [
    'NIFTY BANKNIFTY OPTION BUYING LIVE',
    'NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE',
    'GOLD BTCUSD TRADING LIVE',
    'FOREX GOLD BTCUSD TRADING LIVE'
  ];
  let discoveredLiveResults = [];
  const liveQuery = $('youtubeLiveQuery');
  const livePreset = $('youtubeLivePreset');
  const liveResultsHost = $('youtubeLiveResults');
  if (liveQuery && livePreset && liveResultsHost && $('youtubeLiveSearch')) {
    livePreset.addEventListener('change', () => {
      if (livePreset.value !== '__custom__') liveQuery.value = livePreset.value;
      else liveQuery.focus();
    });
    async function searchCurrentLives() {
      const query = liveQuery.value.trim();
      if (query.length < 3 || query.length > 160) return setMessage('Enter a search query from 3 to 160 characters.');
      if (!liveSearchPresets.some(item => item.toLowerCase() === query.toLowerCase())) {
        try { await api('/api/multi-streams/discovery/custom-query', {method:'POST', body:JSON.stringify({query})}); }
        catch (saveError) { setMessage('Custom query could not be saved for scheduled discovery: ' + saveError.message); }
      }
      const searchButton = $('youtubeLiveSearch');
      searchButton.disabled = true;
      searchButton.textContent = 'Searching YouTube…';
      liveResultsHost.replaceChildren(node('div','hint','Checking currently active public livestreams…'));
      try {
        const result = await api('/api/multi-streams/search-live', {
          method:'POST', body:JSON.stringify({query, limit:10})
        });
        discoveredLiveResults = Array.isArray(result.results) ? result.results : [];
        liveResultsHost.replaceChildren();
        if (!discoveredLiveResults.length) {
          liveResultsHost.appendChild(node('div','hint','No currently live public videos were found for this query. Try another preset or custom query. Scheduled and replay videos are intentionally excluded.'));
        }
        discoveredLiveResults.forEach((item,index) => {
          const row = node('div','multi-stream-row');
          row.appendChild(node('b','multi-stream-name',item.title));
          row.appendChild(node('div','multi-stream-meta',`${item.channel_name} · LIVE NOW · found ${item.discovered_at || 'just now'}`));
          const actions = node('div','multi-stream-actions');
          const open = document.createElement('a'); open.className='link'; open.href=item.video_url; open.target='_blank'; open.rel='noopener noreferrer'; open.textContent='Open livestream';
          actions.appendChild(open);
          actions.appendChild(button('Save channel','secondary','save-live',{index}));
          row.appendChild(actions);
          liveResultsHost.appendChild(row);
        });
        setMessage(`${result.count || 0} verified current LIVE result(s) for: ${query}`);
      } catch (error) {
        liveResultsHost.replaceChildren(node('div','hint badtxt',error.message));
        setMessage('YouTube search failed: ' + error.message);
      } finally {
        searchButton.disabled = false;
        searchButton.textContent = 'Search current LIVE videos';
      }
    }
    $('youtubeLiveSearch').addEventListener('click', searchCurrentLives);
    liveResultsHost.addEventListener('click', async event => {
      const control = event.target.closest('button[data-action="save-live"]');
      if (!control) return;
      const item = discoveredLiveResults[Number(control.dataset.index)];
      if (!item) return setMessage('This search result expired. Search again.');
      const market = $('multiMarket').value;
      const stableUrl = item.channel_url || item.video_url;
      const body = {
        name: item.channel_name && item.channel_name !== 'Unknown channel' ? item.channel_name : item.title,
        categories: market,
        url: stableUrl,
        default_underlying: $('multiUnderlying').value || 'NIFTY',
        default_mt5_symbol: $('multiMt5Symbol').value.trim().toUpperCase() || 'XAUUSD'
      };
      control.disabled = true;
      try {
        const saved = await api('/api/multi-streams/channels',{method:'POST',body:JSON.stringify(body)});
        setMessage(`${saved.channel.name} saved to the ${market} catalogue (${saved.count}/50). Start it from the channel list when ready.`);
        await refreshAll();
        if ($('multiChannel').querySelector(`option[value="${CSS.escape(saved.channel.id)}"]`)) $('multiChannel').value=saved.channel.id;
      } catch (error) {
        setMessage('Could not save this live channel: ' + error.message);
        control.disabled = false;
      }
    });
  }

  const autoDiscoveryHost = $('youtubeAutoDiscoveryState');
  async function refreshAutoDiscoveryState() {
    if (!autoDiscoveryHost) return;
    try {
      const state = await api('/api/multi-streams/discovery/status');
      const nextAt = state.next_scan_at ? new Date(state.next_scan_at).toLocaleString() : 'starting now';
      const lastAt = state.last_scan_at ? new Date(state.last_scan_at).toLocaleString() : 'not yet scanned';
      const lines = [node('div','hint',`Last scan: ${lastAt} · next scan: ${nextAt} · every 15 minutes`),
        node('div','hint',`Verified live results: ${state.query_results_count || 0} · saved channels: ${state.catalog_count ?? '—'} · active AI feeds: ${state.active_count ?? 0}/1`)];
      if (state.active_auto_stream) lines.push(node('div','notice',`Auto-following: ${state.active_auto_stream.channel_name || state.active_auto_stream.stream_id} · ${state.active_auto_stream.status || 'STARTING'}`));
      (state.latest_results || []).slice(0,10).forEach(item => {
        const row = node('div','multi-stream-row');
        row.appendChild(node('b','multi-stream-name',item.title || 'YouTube livestream'));
        row.appendChild(node('div','multi-stream-meta',`${item.channel_name || 'Unknown channel'} · ${item.market_type || 'UNCLASSIFIED'} · ${item.search_query || ''} · ${item.catalogued ? 'saved' : 'not catalogued'}`));
        if (item.video_url && /^https:\/\//i.test(item.video_url)) {
          const link = document.createElement('a'); link.className='link'; link.href=item.video_url; link.target='_blank'; link.rel='noopener noreferrer'; link.textContent='Open current livestream'; row.appendChild(link);
        }
        lines.push(row);
      });
      if (state.last_scan_errors && state.last_scan_errors.length) lines.push(node('div','hint badtxt',`${state.last_scan_errors.length} search error(s); next cycle will retry.`));
      autoDiscoveryHost.replaceChildren(...lines);
    } catch (error) { autoDiscoveryHost.replaceChildren(node('div','hint badtxt','Automatic discovery status unavailable: ' + error.message)); }
  }
  refreshAutoDiscoveryState();
  setInterval(refreshAutoDiscoveryState, 60000);
})();
'''

    readme = readme_path.read_text(encoding="utf-8")
    if "YouTube current-LIVE search" not in readme:
        readme += '''\n\n## YouTube current-LIVE search\n\nThe Windows dashboard includes four search presets (NIFTY/BANKNIFTY option buying, NIFTY/BANKNIFTY/SENSEX, GOLD/BTCUSD, and FOREX/GOLD/BTCUSD) plus a custom query field. Search uses yt-dlp and displays only results explicitly marked as currently live and public. Save a result to the channel catalogue, then start the one permitted feed. See `docs/YOUTUBE_LIVE_SEARCH.md`.\n'''

    doc = '''# YouTube current-LIVE discovery\n\nThe dashboard provides four searches and a custom query. The backend passes a length-limited query to yt-dlp as one argument; it does not invoke a shell or accept arbitrary URLs as search commands. The endpoint returns only flat-search entries marked `is_live=true` or `live_status=is_live` with public availability.\n\nResults contain the video URL, channel name/home URL, title and discovery timestamp. A result can be saved to the 50-entry catalogue. The backend scheduler runs immediately at startup and every 15 minutes, plus an optional custom query saved from the dashboard. New public live channels are saved automatically. It fills every hardware-adaptive analysis slot (two by default on the target i3-7100 / 8 GB PC). An auto-managed feed is stopped only after full yt-dlp metadata confirms that it is no longer live; a transient network error remains UNKNOWN and does not stop it. This continues when the browser is closed.\n\nPreset searches:\n\n- `NIFTY BANKNIFTY OPTION BUYING LIVE`\n- `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`\n- `GOLD BTCUSD TRADING LIVE`\n- `FOREX GOLD BTCUSD TRADING LIVE`\n\nAny custom search text from the user is accepted up to 160 characters. Searches return at most 10 results. No result means no verified current public livestream was found; the app never substitutes an old recording.\n'''

    test = r'''import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from youtube_channels import search_live_streams  # noqa: E402


class FakeProcess:
    def __init__(self, payload, code=0, stderr=b""):
        self.returncode = code
        self.payload = json.dumps(payload).encode("utf-8")
        self.stderr = stderr
        self.killed = False
    async def communicate(self):
        return self.payload, self.stderr
    def kill(self):
        self.killed = True
    async def wait(self):
        return None


class YouTubeLiveSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_current_public_live_results_are_returned(self):
        entries = [
            {"id":"live123", "title":"Gold live", "channel":"A", "channel_url":"https://www.youtube.com/@a", "is_live":True, "availability":"public"},
            {"id":"upcoming1", "title":"LIVE later", "channel":"B", "live_status":"is_upcoming", "availability":"public"},
            {"id":"replay1", "title":"Yesterday live", "channel":"C", "live_status":"was_live", "availability":"public"},
            {"id":"private1", "title":"Private live", "channel":"D", "is_live":True, "availability":"private"},
            {"id":"unknown1", "title":"Availability unknown", "channel":"E", "is_live":True, "availability":"public"},
            {"id":"nochannel1", "title":"No channel URL", "channel":"E2", "is_live":True, "availability":"public"},
            {"id":"live456", "title":"Nifty live", "channel":"F", "channel_url":"https://www.youtube.com/@f", "live_status":"is_live", "availability":"public"},
        ]
        fake = FakeProcess({"entries":entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)) as run:
            results = await search_live_streams("GOLD BTCUSD TRADING LIVE", 10)
        self.assertEqual([x["video_id"] for x in results], ["live123", "live456"])
        self.assertTrue(all(x["is_live"] is True for x in results))
        self.assertEqual(run.await_args.args[-1], "ytsearch15:GOLD BTCUSD TRADING LIVE")

    async def test_result_limit_is_clamped_to_ten(self):
        entries = [{"id":f"id{i}","title":"Live","channel_url":f"https://www.youtube.com/@channel{i}","is_live":True,"availability":"public"} for i in range(15)]
        fake = FakeProcess({"entries":entries})
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            results = await search_live_streams("NIFTY LIVE", 1000)
        self.assertEqual(len(results), 10)

    async def test_empty_query_rejected_before_process(self):
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock()) as run:
            with self.assertRaises(ValueError):
                await search_live_streams(" ", 10)
        run.assert_not_awaited()

    async def test_command_failure_is_reported(self):
        fake = FakeProcess({}, code=1, stderr=b"network unavailable")
        with patch("youtube_channels.asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake)):
            with self.assertRaisesRegex(RuntimeError, "YouTube live search failed"):
                await search_live_streams("FOREX GOLD LIVE", 10)


if __name__ == "__main__":
    unittest.main()
'''

    test_path = root / "tests" / "test_youtube_live_search.py"
    doc_path = root / "docs" / "YOUTUBE_LIVE_SEARCH.md"
    changes = {
        helper_path: helper,
        manager_path: manager,
        index_path: index,
        js_path: js,
        main_path: main_source,
        backend / "youtube_live_scheduler.py": scheduler_package_path.read_text(encoding="utf-8"),
        readme_path: readme,
        test_path: test,
        doc_path: doc,
    }
    marker = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    for path in changes:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + f".pre-live-search-{marker}.bak"))
    for path, content in changes.items():
        path.write_text(content.rstrip() + "\n", encoding="utf-8", newline="\n")
    print("Installed four preset YouTube searches, custom live search, safe current-live API, UI results, tests and docs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
