from pathlib import Path
import re
root = Path(__file__).resolve().parent

def rep_once(text, old, new, label):
    n=text.count(old)
    if n != 1:
        raise RuntimeError(f'{label}: expected one anchor, found {n}')
    return text.replace(old,new,1)

# 1. Hardware manager diagnostics + multi-feed profile status.
p = root/'backend/multi_stream_manager.py'; s=p.read_text(encoding='utf-8')
# Remove duplicated status metadata introduced by an earlier patch pass.
s=s.replace('''        return {"streams": streams, "active_count": _active_count(), "active_limit": _active_limit(),
                "max_active_streams": MAX_ACTIVE_STREAMS, "resource_profile": _resource_snapshot(),
                "max_active_streams": MAX_ACTIVE_STREAMS, "resource_profile": _resource_snapshot(),
                "max_channels": MAX_CHANNELS, "registered_count": len(_all_channels())}''', '''        resource = _resource_snapshot()
        return {"streams": streams, "active_count": _active_count(), "active_limit": _active_limit(),
                "max_active_streams": MAX_ACTIVE_STREAMS, "hardware_ceiling": int(resource.get("capacity") or 1),
                "resource_profile": resource, "max_channels": MAX_CHANNELS,
                "registered_count": len(_all_channels())}''')
# Resource thresholds: preserve 2 feed capability only while enough free memory and CPU headroom remain.
s=s.replace('''    if available_bytes and available_bytes < 900 * 1024**2:
        capacity = 1
    if cpu_percent is not None and cpu_percent >= 92.0:
        capacity = max(1, capacity - 1)''', '''    if available_bytes and available_bytes < 1_200 * 1024**2:
        capacity = 1
    if cpu_percent is not None and cpu_percent >= 88.0:
        capacity = max(1, capacity - 1)''')
# Worker log diagnostic helper; never expose secrets or allow path traversal.
anchor='''def _session_status(item: dict[str, Any]) -> dict[str, Any]:
'''
helper='''def _worker_log_tail(item: dict[str, Any], max_chars: int = 1800) -> str:
    """Return a bounded, redacted tail for a failed stream worker."""
    name = str(item.get("log_file") or "")
    if not name or Path(name).name != name or not name.startswith(".multi_stream_"):
        return ""
    try:
        raw = (ROOT / name).read_bytes()[-12_000:]
    except OSError:
        return ""
    text = raw.decode("utf-8", "replace")
    if STREAM_INTERNAL_TOKEN:
        text = text.replace(STREAM_INTERNAL_TOKEN, "[REDACTED]")
    text = re.sub(r"(?i)(authorization|cookie|(?:api[_-]?key)|secret|token)(\\s*[=:]\\s*)[^\\s,;]+", r"\\1\\2[REDACTED]", text)
    text = re.sub(r"(?i)([?&](?:token|key|signature|sig)=)[^&\\s]+", r"\\1[REDACTED]", text)
    lines = [line.strip() for line in text.splitlines() if line.strip()][-12:]
    return "\\n".join(lines)[-max_chars:]


'''
s=rep_once(s,anchor,helper+anchor,'worker log helper insertion')
old='''    if proc is not None:
        code = proc.poll()
        if code is not None and item.get("status") not in {"STOPPED", "ERROR"}:
            item["status"] = "ERROR" if code else "STOPPED"
            item["exit_code"] = code
            item["ai_connected"] = False
'''
new='''    if proc is not None:
        code = proc.poll()
        if code is not None and item.get("status") not in {"STOPPED", "ERROR"}:
            item["status"] = "ERROR" if code else "STOPPED"
            item["exit_code"] = code
            item["ai_connected"] = False
        if code not in (None, 0) and item.get("status") == "ERROR":
            tail = _worker_log_tail(item)
            if tail:
                item["worker_log_tail"] = tail
                if not item.get("last_error"):
                    item["last_error"] = tail.splitlines()[-1][:300]
            elif not item.get("last_error"):
                item["last_error"] = f"Stream worker exited with code {code}; no diagnostic log was written."
'''
s=rep_once(s,old,new,'capture process exit diagnostic')
s=s.replace('''    result["pid_alive"] = bool(proc is not None and proc.poll() is None or (pid and _pid_alive(int(pid))))
    result["status"] = item.get("status") or "STARTING"''', '''    result["pid_alive"] = bool(proc is not None and proc.poll() is None or (pid and _pid_alive(int(pid))))
    if item.get("status") == "ERROR" and not result.get("worker_log_tail"):
        tail = _worker_log_tail(item)
        if tail:
            result["worker_log_tail"] = tail
    result["status"] = item.get("status") or "STARTING"''')
# Error stream cards get actual logs. Status metadata already contains the log tail.
p.write_text(s,encoding='utf-8',newline='\n')

# 2. Discovery status, category merging, and parallel two-at-a-time YouTube searches.
p = root/'backend/youtube_live_scheduler.py'; s=p.read_text(encoding='utf-8')
s=s.replace('''keeps a dashboard catalogue of results, and auto-runs at most one analysis feed.''', '''keeps a dashboard catalogue of results, and auto-fills the hardware-adaptive concurrent analysis slots.''')
# Merge newly discovered market categories when the same channel is returned by NSE and MT5 searches.
old='''    for existing in channels:
        if str(existing.get("url") or "").rstrip("/") == channel_url.rstrip("/"):
            return str(existing["id"])
'''
new='''    for existing in channels:
        if str(existing.get("url") or "").rstrip("/") == channel_url.rstrip("/"):
            market_type = str(result.get("market_type") or "")
            categories = list(dict.fromkeys([*(existing.get("categories") or []), market_type]))
            if market_type in {"NSE_OPTIONS", "MT5"} and categories != (existing.get("categories") or []):
                merged = dict(existing)
                merged["categories"] = categories
                manager._save_override(merged)
            return str(existing["id"])
'''
s=rep_once(s,old,new,'merge discovered categories for existing channel')
# Status returns all followed feeds and the real resource-derived capacity.
old='''def get_discovery_state() -> dict[str, Any]:
    state = _read_state()
    state.setdefault("enabled", True)
    state.setdefault("poll_seconds", POLL_SECONDS)
    state.setdefault("queries", [q for q, _ in PRESET_QUERIES])
    state.setdefault("latest_results", [])
    state.setdefault("last_scan_at", None)
    state.setdefault("next_scan_at", None)
    state.setdefault("active_auto_stream", None)
    state.setdefault("active_auto_streams", [])
    state.setdefault("suppressed_video_ids", [])
    state.setdefault("last_scan_errors", [])
    state.setdefault("custom_query", "")
    return state
'''
new='''def get_discovery_state() -> dict[str, Any]:
    state = _read_state()
    state.setdefault("enabled", True)
    state.setdefault("poll_seconds", POLL_SECONDS)
    state.setdefault("queries", [q for q, _ in PRESET_QUERIES])
    state.setdefault("latest_results", [])
    state.setdefault("last_scan_at", None)
    state.setdefault("next_scan_at", None)
    state.setdefault("active_auto_stream", None)
    state.setdefault("active_auto_streams", [])
    state.setdefault("suppressed_video_ids", [])
    state.setdefault("last_scan_errors", [])
    state.setdefault("custom_query", "")
    try:
        import multi_stream_manager as manager
        state["active_limit"] = manager._active_limit()
        state["resource_profile"] = manager._resource_snapshot()
        state["active_count"] = manager._active_count()
    except Exception:
        state.setdefault("active_limit", 1)
        state.setdefault("active_count", 0)
    return state
'''
s=rep_once(s,old,new,'discovery state reports adaptive capacity')
# Run searches in bounded parallel pairs instead of sequentially. Results are reassembled in preset order.
start=s.index('    state = get_discovery_state()\n    started = _now()\n    results: list[dict[str, Any]] = []\n    errors: list[dict[str, str]] = []\n    seen: set[str] = set()\n    for query, market_type in _query_list(state):')
end=s.index('\n\n    # Retain a bounded dashboard record', start)
replacement='''    state = get_discovery_state()
    started = _now()
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen: set[str] = set()
    queries = _query_list(state)
    search_slots = asyncio.Semaphore(2)

    async def run_query(query: str, market_type: str):
        async with search_slots:
            try:
                found = await search_live_streams(query, max_results=10)
                return query, market_type, found, None
            except Exception as exc:
                return query, market_type, [], f"{type(exc).__name__}: {str(exc)[:320]}"

    query_results = await asyncio.gather(*(run_query(query, market) for query, market in queries))
    for query, market_type, found, error in query_results:
        if error:
            errors.append({"query": query, "error": error})
            LOG.warning("YouTube discovery query failed (%s): %s", query, error)
            continue
        for raw in found:
            classified = _classify(raw, query, market_type)
            if not classified:
                continue
            video_id = str(classified.get("video_id") or classified.get("video_url") or "")
            if not video_id or video_id in seen:
                continue
            seen.add(video_id)
            if classified.get("market_type") in {"NSE_OPTIONS", "MT5"}:
                channel_id = _save_discovered_channel(manager, classified)
            else:
                channel_id = None  # Unsupported SENSEX-only results remain visible but cannot be auto-followed.
            classified["channel_id"] = channel_id
            classified["catalogued"] = channel_id is not None
            results.append(classified)'''
s=s[:start]+replacement+s[end:]
s=s.replace('''    old = state.get("latest_results") if isinstance(state.get("latest_results"), list) else []
    state["latest_results"] = results[:40]''','''    state["latest_results"] = results[:40]''')
s=s.replace('''    state["active_limit"] = manager._active_limit()
    state["resource_profile"] = manager._resource_snapshot()''','''    state["active_limit"] = manager._active_limit()
    state["active_count"] = manager._active_count()
    state["resource_profile"] = manager._resource_snapshot()''')
s=s.replace('''    LOG.info("YouTube discovery active: 4 preset queries + optional custom query every 15 minutes; feed state checked every 60 seconds.")''','''    LOG.info("YouTube discovery active: four preset queries + optional custom query every 15 minutes; up to the resource-adaptive shared-AI feed limit; feed state checked every 60 seconds.")''')
p.write_text(s,encoding='utf-8',newline='\n')

# 3. Local AI reports measured visual inference latency for the adaptive stream scheduler.
p = root/'backend/local_ai.py'; s=p.read_text(encoding='utf-8')
anchor='''_counters_lock = threading.Lock()
_counters = {
'''
repl='''_counters_lock = threading.Lock()
_vision_metrics_lock = threading.Lock()
_vision_metrics = {"samples": 0, "last_processing_seconds": 0.0, "average_processing_seconds": 0.0}
_counters = {
'''
s=rep_once(s,anchor,repl,'vision metrics state')
anchor='''def _counters_snapshot() -> dict[str, int]:
    with _counters_lock:
        return dict(_counters)


'''
repl='''def _counters_snapshot() -> dict[str, int]:
    with _counters_lock:
        return dict(_counters)


def _record_vision_duration(seconds: float) -> None:
    duration = max(0.0, min(600.0, float(seconds)))
    with _vision_metrics_lock:
        previous = float(_vision_metrics.get("average_processing_seconds") or 0.0)
        samples = int(_vision_metrics.get("samples") or 0)
        _vision_metrics["last_processing_seconds"] = round(duration, 2)
        _vision_metrics["average_processing_seconds"] = round(duration if not samples else previous * 0.7 + duration * 0.3, 2)
        _vision_metrics["samples"] = min(1_000_000, samples + 1)


def _vision_metrics_snapshot() -> dict[str, float | int]:
    with _vision_metrics_lock:
        return dict(_vision_metrics)


'''
s=rep_once(s,anchor,repl,'vision latency helpers')
# Record time after acquiring the one shared vision lane.
s=s.replace('''    await _acquire(_vision_semaphore, "vision_dropped_busy")
    _counter("vision_requests")
    try:''','''    await _acquire(_vision_semaphore, "vision_dropped_busy")
    _counter("vision_requests")
    vision_started = time.monotonic()
    try:''')
s=s.replace('''    finally:
        _vision_semaphore.release()


def _load_whisper_model''','''    finally:
        _record_vision_duration(time.monotonic() - vision_started)
        _vision_semaphore.release()


def _load_whisper_model''')
s=s.replace('''        "counters": _counters_snapshot(),
        "ollama_error": endpoint_error,''','''        "counters": _counters_snapshot(),
        "vision_metrics": _vision_metrics_snapshot(),
        "ollama_error": endpoint_error,''')
p.write_text(s,encoding='utf-8',newline='\n')

# 4. Shared round-robin review scheduling prevents two feed workers from hitting Qwen together.
p = root/'backend/stream_ingest.py'; s=p.read_text(encoding='utf-8')
s=s.replace('import logging\nimport os\n', 'import logging\nimport math\nimport os\n')
# Pure helper for deterministic schedule/coverage tests.
anchor='''def source_asset_matches(source_asset: str, underlying: str) -> bool:
    return source_asset.strip().upper() == underlying.strip().upper()


'''
repl='''def source_asset_matches(source_asset: str, underlying: str) -> bool:
    return source_asset.strip().upper() == underlying.strip().upper()


def next_shared_review_delay(active_stream_ids: list[str], stream_id: str, now_monotonic: float,
                             slot_seconds: float) -> tuple[float, int, int]:
    """Return a stable non-overlapping review slot in the shared local-model lane."""
    ids = sorted(set(str(value) for value in active_stream_ids if value))
    if stream_id not in ids:
        ids.append(stream_id)
        ids.sort()
    count = max(1, len(ids))
    slot = ids.index(stream_id)
    spacing = max(10.0, min(240.0, float(slot_seconds)))
    period = spacing * count
    phase = float(now_monotonic) % period
    target = spacing * slot
    delay = (target - phase) % period
    if delay < 1.0:
        delay = period
    return round(delay, 3), count, slot


'''
s=rep_once(s,anchor,repl,'shared review scheduler helper')
old='''    async def review_loop(self) -> None:
        # Stable per-stream phase offsets spread requests across the single shared
        # Qwen lane. This avoids simultaneous review bursts when several feeds start.
        try:
            phase_seed = sum((index + 1) * ord(char) for index, char in enumerate(self.session_id))
            phase_seconds = phase_seed % max(1, min(24, self.args.review_seconds // 2))
        except Exception:
            phase_seconds = 0
        if phase_seconds:
            await asyncio.sleep(float(phase_seconds))
        while not self.stop_event.is_set():
            try:
                await asyncio.wait_for(self.stop_event.wait(), timeout=self.args.review_seconds)
                break
            except asyncio.TimeoutError:
                pass
'''
new='''    async def _next_shared_review_slot(self) -> tuple[float, int, int, float]:
        """Use a round-robin slot and measured Qwen latency across all active feeds."""
        active_ids = [self.session_id]
        try:
            response = await self.http.get(self.api_base + "/api/multi-streams/status", timeout=2.5)
            response.raise_for_status()
            payload = response.json()
            active_ids = [
                str(item.get("stream_id")) for item in payload.get("streams", [])
                if item.get("stream_id") and item.get("pid_alive")
                and str(item.get("status") or "").upper() not in {"STOPPED", "ERROR", "ENDED"}
            ] or [self.session_id]
        except Exception:
            active_ids = [self.session_id]
        average_vision_seconds = 0.0
        try:
            response = await self.http.get(self.api_base + "/api/local-ai/status", timeout=2.5)
            if response.is_success:
                metrics = (response.json().get("vision_metrics") or {})
                average_vision_seconds = float(metrics.get("average_processing_seconds") or 0.0)
        except Exception:
            pass
        base_spacing = max(45.0, float(self.args.review_seconds))
        # Allow the measured Qwen duration plus headroom before assigning the next
        # feed's turn. On first launch, use the conservative 45-second slot.
        spacing = max(base_spacing, min(180.0, average_vision_seconds * 1.25 + 8.0))
        delay, active_count, slot = next_shared_review_delay(
            active_ids, self.session_id, time.monotonic(), spacing
        )
        return delay, active_count, slot, spacing

    async def review_loop(self) -> None:
        # Every feed captures concurrently, but vision requests take stable, measured
        # round-robin slots on the one shared Qwen model lane.
        while not self.stop_event.is_set():
            delay, active_count, slot, spacing = await self._next_shared_review_slot()
            LOG.debug("Shared Qwen slot: feed=%s slot=%s/%s spacing=%.1fs next=%.1fs",
                      self.session_id, slot + 1, active_count, spacing, delay)
            try:
                await asyncio.wait_for(self.stop_event.wait(), timeout=delay)
                break
            except asyncio.TimeoutError:
                pass
'''
s=rep_once(s,old,new,'replace random review phase with shared AI scheduler')
p.write_text(s,encoding='utf-8',newline='\n')

# 5. Dashboard shows actual active capacity, search error causes, and per-worker diagnostic logs.
p = root/'backend/static/index.html'; s=p.read_text(encoding='utf-8')
s=s.replace('50 SAVED CHANNELS · 2 SHARED-AI FEEDS BY DEFAULT','50 SAVED CHANNELS · ADAPTIVE SHARED-AI FEEDS')
s=s.replace('Maximum simultaneous streams (adaptive · 2 by default, up to 3 after upgrade)','Concurrent live analysis limit (automatically adjusted to CPU/RAM headroom)')
s=s.replace('Maximum simultaneous streams (adaptive · up to 2 on this PC)','Concurrent live analysis limit (hardware-adjusted)')
s=s.replace('''<div><label for="multiActiveLimit">Concurrent live analysis limit (automatically adjusted to CPU/RAM headroom)</label><input id="multiActiveLimit" type="number" min="1" max="3" value="2"></div>''','''<div><label for="multiActiveLimit">Concurrent live analysis limit (automatically adjusted to CPU/RAM headroom)</label><input id="multiActiveLimit" type="number" min="1" max="3" value="2"></div>''')
s=s.replace('''<b>Performance note:</b> Save up to 50 channels. On the Intel Core i3-7100 / 8 GB PC, the hard capture ceiling is ten feeds total (five NSE + five MT5), subject to adaptive CPU/RAM admission. All feeds share one Qwen vision lane and one Whisper speech lane; reviews are staggered and stale work is dropped.''','''<b>Performance note:</b> Save up to 50 channels. On the Intel Core i3-7100 / 8 GB PC, the hard capture ceiling is ten feeds total (five NSE + five MT5), subject to adaptive CPU/RAM admission. All feeds share one Qwen vision lane and one Whisper speech lane; reviews are staggered and stale work is dropped.''')
p.write_text(s,encoding='utf-8',newline='\n')

p = root/'backend/static/multi-streams.js'; s=p.read_text(encoding='utf-8')
s=s.replace("const stoppableStatus = item => item && item.status !== 'STOPPED';", "const stoppableStatus = item => item && !['STOPPED','ERROR','ENDED'].includes(item.status) && item.pid_alive;")
# Show a restart action for errored or dead workers, never a fake Stop+Start pair.
s=s.replace("if (stoppableStatus(item)) actions.appendChild(button('Stop livestream', 'danger', 'stop', {streamId:item.stream_id}));", "if (stoppableStatus(item)) actions.appendChild(button('Stop livestream', 'danger', 'stop', {streamId:item.stream_id}));")
s=s.replace("else if (!active) actions.appendChild(button(url ? 'Start' : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));", "else if (!active) actions.appendChild(button(url ? (item?.status === 'ERROR' ? 'Retry stream' : 'Start') : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));")
# Render useful worker crash details without dumping a full unbounded log to every card.
anchor="""      if (item.last_error) card.appendChild(node('div', 'multi-stream-meta badtxt', item.last_error));
"""
repl="""      if (item.last_error) card.appendChild(node('div', 'multi-stream-meta badtxt', item.last_error));
      if (item.status === 'ERROR' && item.worker_log_tail) {
        const diagnostic = document.createElement('details');
        diagnostic.className = 'multi-stream-diagnostics';
        const summary = node('summary', 'hint badtxt', 'Worker startup diagnostics');
        const pre = node('pre', 'tiny', item.worker_log_tail);
        diagnostic.append(summary, pre); card.appendChild(diagnostic);
      }
"""
s=rep_once(s,anchor,repl,'worker diagnostics visible in dashboard')
# The UI input max must follow the current hardware ceiling, not the theoretical software cap.
s=s.replace("$('multiActiveLimit').max = String(status.max_active_streams || 3); $('multiActiveLimit').value = String(status.active_limit || 2);", "$('multiActiveLimit').max = String(status.hardware_ceiling || status.resource_profile?.capacity || 2); $('multiActiveLimit').value = String(status.active_limit || 1);")
s=s.replace("$('multiActiveCount').textContent = `${status.active_count || 0} / ${status.active_limit || 2} active · ${status.resource_profile?.physical_cores || 2} cores · shared AI lanes`;", "$('multiActiveCount').textContent = `${status.active_count || 0} / ${status.active_limit || 1} active · CPU ${status.resource_profile?.cpu_percent ?? '—'}% · RAM free ${status.resource_profile?.memory_available_mb ?? '—'} MB · shared Qwen/Whisper`;")
# Full search error reasons + quick scan control.
old="""      const lines = [node('div','hint',`Last scan: ${lastAt} · next scan: ${nextAt} · every 15 minutes`),
        node('div','hint',`Verified live results: ${state.query_results_count || 0} · saved channels: ${state.catalog_count ?? '—'} · active AI feeds: ${state.active_count ?? 0}/1`)];
      if (state.active_auto_stream) lines.push(node('div','notice',`Auto-following: ${state.active_auto_stream.channel_name || state.active_auto_stream.stream_id} · ${state.active_auto_stream.status || 'STARTING'}`));
"""
new="""      const activeLimit = state.active_limit || state.resource_profile?.capacity || 1;
      const profile = state.resource_profile || {};
      const lines = [node('div','hint',`Last scan: ${lastAt} · next scan: ${nextAt} · every 15 minutes`),
        node('div','hint',`Verified live results: ${state.query_results_count || 0} · saved channels: ${state.catalog_count ?? '—'} · active AI feeds: ${state.active_count ?? 0}/${activeLimit} · ${profile.physical_cores || '—'} physical cores · ${profile.memory_available_mb ?? '—'} MB free RAM`)];
      if (Array.isArray(state.active_auto_streams) && state.active_auto_streams.length) {
        state.active_auto_streams.forEach(feed => lines.push(node('div','notice',`Auto-following: ${feed.channel_name || feed.stream_id} · ${feed.status || 'STARTING'} · ${feed.query || ''}`)));
      } else if (state.active_auto_stream) lines.push(node('div','notice',`Auto-following: ${state.active_auto_stream.channel_name || state.active_auto_stream.stream_id} · ${state.active_auto_stream.status || 'STARTING'}`));
      const scanNow = button('Scan now', 'secondary', 'scan-now');
      scanNow.addEventListener('click', async () => {
        scanNow.disabled = true; scanNow.textContent = 'Scanning…';
        try { await api('/api/multi-streams/discovery/scan-now',{method:'POST',body:'{}'}); await refreshAutoDiscoveryState(); }
        catch (scanError) { lines.push(node('div','hint badtxt',`Scan failed: ${scanError.message}`)); autoDiscoveryHost.replaceChildren(...lines); }
        finally { scanNow.disabled = false; scanNow.textContent = 'Scan now'; }
      });
      lines.push(scanNow);
"""
s=rep_once(s,old,new,'render adaptive feed count and scan control')
old="""      if (state.last_scan_errors && state.last_scan_errors.length) lines.push(node('div','hint badtxt',`${state.last_scan_errors.length} search error(s); next cycle will retry.`));
      autoDiscoveryHost.replaceChildren(...lines);
"""
new="""      if (state.last_scan_errors && state.last_scan_errors.length) {
        lines.push(node('div','hint badtxt',`${state.last_scan_errors.length} search error(s); the scheduler will retry automatically. Details:`));
        state.last_scan_errors.slice(0,5).forEach(error => {
          const row = node('div','multi-stream-meta badtxt',`${error.query || 'YouTube search'} — ${error.error || 'unknown search failure'}`);
          lines.push(row);
        });
      }
      if (state.auto_start_errors && state.auto_start_errors.length) {
        state.auto_start_errors.slice(0,3).forEach(error => lines.push(node('div','multi-stream-meta badtxt',`Auto-start ${error.channel || ''}: ${error.error || ''}`)));
      }
      autoDiscoveryHost.replaceChildren(...lines);
"""
s=rep_once(s,old,new,'surface exact YouTube search failure diagnostics')
p.write_text(s,encoding='utf-8',newline='\n')

# 6. Keep install profile/docs consistent with adaptive 2-feed shared model design.
p = root/'backend/.env.example'; s=p.read_text(encoding='utf-8')
s=s.replace('# 50 saved channels; 2 active feeds by default on the dual-core/8 GB PC, downshift to 1 under load.\n# Hard cap is 1 globally across NSE and MT5; stale work is dropped to protect responsiveness.', '# 50 saved channels; up to 2 active feed workers on the dual-core / 8 GB PC.\n# One Qwen and one Whisper lane are shared; workers stagger visual reviews and capacity downshifts under load.')
p.write_text(s,encoding='utf-8',newline='\n')

print('adaptive concurrency, diagnostics, and multi-feed UI fixes applied')
