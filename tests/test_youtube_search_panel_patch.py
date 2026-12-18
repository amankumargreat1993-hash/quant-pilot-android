"""Regression coverage for placing YouTube search inside the correct dashboard card."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qp_youtube_live_search_patcher", PACKAGE / "apply_youtube_live_search.py")
PATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(PATCHER)


class YouTubeSearchPanelPatchTests(unittest.TestCase):
    def setUp(self):
        self.index = '''<section class="card multi-stream-card" id="multiStreamWorkspace">
    <div class="section-head"><h2>Multi-channel live monitor</h2></div>
    <div class="grid2 compact-grid">
      <div><label for="multiMarket">Channel category</label><select id="multiMarket"></select></div>
    </div>
    <details><div class="grid2 compact-grid"><label>Other settings</label></div></details>
</section>
<section><div class="grid2 compact-grid">Other card</div></section>
'''
        self.panel = '<div class="multi-live-search"><button id="youtubeLiveSearch">Search</button></div>\n'

    def test_inserts_before_multichannel_controls_not_first_generic_grid(self):
        result = PATCHER.inject_live_search_panel(self.index, self.panel)
        self.assertEqual(result.count('id="youtubeLiveSearch"'), 1)
        self.assertLess(result.index(self.panel), result.index('for="multiMarket"'))
        self.assertLess(result.index('id="multiStreamWorkspace"'), result.index(self.panel))

    def test_is_idempotent(self):
        first = PATCHER.inject_live_search_panel(self.index, self.panel)
        second = PATCHER.inject_live_search_panel(first, self.panel)
        self.assertEqual(first, second)

    def test_missing_or_ambiguous_multichannel_anchor_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "found 0"):
            PATCHER.inject_live_search_panel('<section>No correct anchor</section>', self.panel)
        duplicate = self.index.replace(
            '    <div class="grid2 compact-grid">\n      <div><label for="multiMarket">',
            '    <div class="grid2 compact-grid">\n      <div><label for="multiMarket">',
        ) + '    <div class="grid2 compact-grid">\n      <div><label for="multiMarket">'
        with self.assertRaisesRegex(RuntimeError, "found 2"):
            PATCHER.inject_live_search_panel(duplicate, self.panel)


    def test_manual_stop_remains_available_during_starting_or_stale_pid_states(self):
        source = """
  const activeStatus = item => item && !['STOPPED','ERROR'].includes(item.status) && item.pid_alive;
    if (active) actions.appendChild(button('Stop', 'danger', 'stop', {streamId:item.stream_id}));
    if (active && item?.frame_found) actions.appendChild(button(state.expandedFrames.has(item.stream_id) ? 'Hide frame' : 'Show frame', 'secondary', 'frame', {streamId:item.stream_id}));
    else actions.appendChild(button(url ? 'Start' : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));
  if(action==='stop') { await api(`/api/multi-streams/instances/${encodeURIComponent(control.dataset.streamId)}/stop`,{method:'POST',body:'{}'}); }
"""
        result = PATCHER.patch_manual_stop_controls(source)
        self.assertIn("const stoppableStatus = item => Boolean(item && item.pid_alive);", result)
        self.assertIn("const retryableStatus = item => !stoppableStatus(item)", result)
        self.assertIn("if (stoppableStatus(item)) actions.appendChild(button('Stop livestream'", result)
        self.assertIn("else if (retryableStatus(item)) actions.appendChild(button(url ?", result)
        self.assertIn("/api/multi-streams/instances/${encodeURIComponent(control.dataset.streamId)}/stop", result)

    def test_manual_stop_patch_is_idempotent(self):
        source = """
  const activeStatus = item => item && !['STOPPED','ERROR'].includes(item.status) && item.pid_alive;
    if (active) actions.appendChild(button('Stop', 'danger', 'stop', {streamId:item.stream_id}));
    if (active && item?.frame_found) actions.appendChild(button(state.expandedFrames.has(item.stream_id) ? 'Hide frame' : 'Show frame', 'secondary', 'frame', {streamId:item.stream_id}));
    else actions.appendChild(button(url ? 'Start' : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));
  if(action==='stop') { await api(`/api/multi-streams/instances/${encodeURIComponent(control.dataset.streamId)}/stop`,{method:'POST',body:'{}'}); }
"""
        once = PATCHER.patch_manual_stop_controls(source)
        self.assertEqual(PATCHER.patch_manual_stop_controls(once), once)


if __name__ == "__main__":
    unittest.main()
