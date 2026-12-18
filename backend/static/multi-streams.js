/* Isolated dashboard controls for up to 50 saved channels and adaptive concurrent stream instances. */
(() => {
  const $ = id => document.getElementById(id);
  const required = ['multiMarket','multiChannel','multiUrl','multiStart','multiStop','multiStopAll','multiStreamList'];
  if (!required.every(id => $(id))) return;

  const state = {channels: [], streams: [], instructions: [], selectedChannel: '', market: 'NSE_OPTIONS', busy: false, queueBusy: false, expandedFrames: new Set()};
  const api = async (path, options = {}) => {
    const response = await fetch(path, {
      cache: 'no-store',
      headers: {'Content-Type':'application/json', ...(options.headers || {})},
      ...options,
    });
    const contentType = response.headers.get('content-type') || '';
    const body = contentType.includes('application/json') ? await response.json() : await response.text();
    if (!response.ok) throw new Error((body && (body.detail || body.message)) || String(body) || `HTTP ${response.status}`);
    return body;
  };
  const node = (tag, cls, value) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (value !== undefined && value !== null) el.textContent = String(value);
    return el;
  };
  const button = (label, cls, action, data = {}) => {
    const el = node('button', cls, label);
    el.type = 'button'; el.dataset.action = action;
    Object.entries(data).forEach(([key, value]) => { el.dataset[key] = String(value ?? ''); });
    return el;
  };
  const marketLabel = value => value === 'MT5' ? 'MT5 · IC Markets' : 'NIFTY / BANKNIFTY';
  const instanceId = (channelId, market) => `${channelId}-${market === 'MT5' ? 'mt5' : 'nse_options'}`;
  const getSelectedChannel = () => state.channels.find(item => item.id === $('multiChannel').value) || null;
  const statusFor = (channelId, market) => state.streams.find(item => item.stream_id === instanceId(channelId, market));
  const activeStatus = item => Boolean(item && !['STOPPED','ERROR','ENDED'].includes(item.status) && item.pid_alive);
  const stoppableStatus = item => Boolean(item && item.pid_alive);
  const retryableStatus = item => !stoppableStatus(item) && (!item || ['STOPPED','ERROR','ENDED'].includes(item.status));
  const setMessage = value => { $('multiMessage').textContent = value; };

  function renderChannelSelect() {
    const market = $('multiMarket').value;
    const previous = $('multiChannel').value || state.selectedChannel;
    const options = state.channels.filter(item => (item.categories || []).includes(market));
    const select = $('multiChannel'); select.replaceChildren();
    options.forEach(item => {
      const option = document.createElement('option'); option.value = item.id;
      option.textContent = `${item.name}${item.url ? '' : ' · URL needed'}`;
      select.appendChild(option);
    });
    const selected = options.find(item => item.id === previous) || options[0];
    if (selected) {
      select.value = selected.id; state.selectedChannel = selected.id;
      $('multiUrl').value = selected.url || '';
      $('multiUnderlying').value = selected.default_underlying || 'NIFTY';
      $('multiMt5Symbol').value = selected.default_mt5_symbol || 'XAUUSD';
    } else {
      state.selectedChannel = ''; $('multiUrl').value = '';
    }
    const isMt5 = market === 'MT5';
    $('multiUnderlyingWrap').classList.toggle('hidden', isMt5);
    $('multiMt5SymbolWrap').classList.toggle('hidden', !isMt5);
    $('multiStreamCount').textContent = `${state.channels.length} / 50 saved`;
  }

  function renderStreamRow(channel, market) {
    const item = statusFor(channel.id, market);
    const active = activeStatus(item);
    const url = item?.url || channel.url || '';
    const card = node('div', 'multi-stream-row');
    const top = node('div', 'multi-stream-top');
    const title = node('div', 'multi-stream-name', channel.name);
    const badge = node('span', 'pill', item ? item.status : (url ? 'STOPPED' : 'URL NEEDED'));
    if (item?.status === 'LIVE') badge.classList.add('green');
    if (item?.status === 'ERROR') badge.classList.add('badtxt');
    top.append(title, badge); card.appendChild(top);

    const meta = node('div', 'multi-stream-meta', `${marketLabel(market)} · ${market === 'MT5' ? (item?.mt5_symbol || channel.default_mt5_symbol || 'XAUUSD') : (item?.underlying || channel.default_underlying || 'NIFTY')} · ${active ? `PID ${item.pid || '—'}` : 'not running'}`);
    card.appendChild(meta);
    if (item) {
      const detail = `Local AI ${item.ai_connected ? 'connected' : 'connecting'} · frames ${Number(item.frames_uploaded || 0)} · audio chunks ${Number(item.audio_chunks || 0)} · heartbeat ${item.heartbeat_age_seconds == null ? '—' : `${item.heartbeat_age_seconds}s ago`}`;
      card.appendChild(node('div', 'multi-stream-meta', detail));
      const decision = `${item.last_decision || 'WAIT'} · reading confidence ${Number(item.last_confidence || 0)}%`;
      card.appendChild(node('div', `multi-decision ${item.last_decision === 'REVIEW_SIGNAL' ? 'goodtxt' : item.last_decision === 'NO_TRADE' ? 'badtxt' : ''}`, decision));
      if (item.last_error) card.appendChild(node('div', 'multi-stream-meta badtxt', item.last_error));
      if (item.status === 'ERROR' && item.worker_log_tail) {
        const diagnostic = document.createElement('details');
        diagnostic.className = 'multi-stream-diagnostics';
        const summary = node('summary', 'hint badtxt', 'Worker startup diagnostics');
        const pre = node('pre', 'tiny', item.worker_log_tail);
        diagnostic.append(summary, pre); card.appendChild(diagnostic);
      }
      if (item.last_review?.signal) {
        const signal = item.last_review.signal;
        const summary = market === 'MT5'
          ? `${signal.symbol || '—'} ${signal.direction || '—'} · Entry ${signal.entry ?? '—'} · SL ${signal.stop_loss ?? '—'} · TP ${signal.target ?? '—'}`
          : `${signal.underlying || '—'} ${signal.option_type || '—'} ${signal.strike || '—'} · Entry ${signal.entry ?? '—'} · SL ${signal.stop_loss ?? '—'} · TP ${signal.target ?? '—'}`;
        card.appendChild(node('div', 'multi-stream-meta', summary));
        const profile = item.last_review.visual_profile || signal.visual_profile || {};
        if (profile.layout_type || profile.signal_presentation) {
          card.appendChild(node('div', 'multi-stream-meta', `Visual layout: ${profile.layout_type || 'UNKNOWN'} · ${profile.signal_presentation || 'UNKNOWN'} · ${profile.platform_label || 'platform not identified'}`));
        }
        const fields = item.last_review.field_evidence || signal.field_evidence || {};
        const entries = Object.entries(fields).filter(([, evidence]) => evidence && evidence.source === 'FRAME');
        if (entries.length) {
          const evidenceBox = node('div', 'multi-stream-meta', `Frame-cited values (${entries.length}):`);
          entries.forEach(([key, evidence]) => {
            evidenceBox.appendChild(node('div', 'tiny', `${key.replaceAll('_',' ')} · ${Number(evidence.confidence || 0)}% · frame ${Number(evidence.frame_index) + 1}: ${evidence.evidence || 'visual evidence'}`));
          });
          card.appendChild(evidenceBox);
        }
        const missing = Array.isArray(item.last_review.missing_fields) ? item.last_review.missing_fields : [];
        if (missing.length) card.appendChild(node('div', 'multi-stream-meta warn', `Visual fields not confirmed: ${missing.join(', ')}`));
      }
      if (item.latest_transcript) card.appendChild(node('div', 'multi-stream-meta', `Transcript: ${item.latest_transcript.slice(-320)}`));
      if (item.frame_found && state.expandedFrames.has(item.stream_id)) {
        const frame = document.createElement('img'); frame.className = 'multi-frame'; frame.alt = `${channel.name} latest independent frame`;
        frame.loading = 'lazy'; frame.src = `/api/multi-streams/instances/${encodeURIComponent(item.stream_id)}/frame.jpg?seq=${encodeURIComponent(item.frame_sequence)}`;
        card.appendChild(frame);
      }
    }

    const actions = node('div', 'multi-stream-actions');
    if (stoppableStatus(item)) actions.appendChild(button('Stop livestream', 'danger', 'stop', {streamId:item.stream_id}));
    if (active && item?.frame_found) actions.appendChild(button(state.expandedFrames.has(item.stream_id) ? 'Hide frame' : 'Show frame', 'secondary', 'frame', {streamId:item.stream_id}));
    else if (retryableStatus(item)) actions.appendChild(button(url ? (item?.status === 'ERROR' ? 'Retry stream' : 'Start') : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));
    if (url) {
      const link = document.createElement('a'); link.className = 'link'; link.href = url; link.target = '_blank'; link.rel = 'noopener noreferrer'; link.textContent = 'Open YouTube';
      actions.appendChild(link);
    }
    actions.appendChild(button('Remove', 'secondary', 'remove', {channelId:channel.id}));
    card.appendChild(actions);
    return card;
  }

  function renderStreams() {
    const market = $('multiMarket').value;
    const channels = state.channels.filter(item => (item.categories || []).includes(market));
    const host = $('multiStreamList'); host.replaceChildren();
    if (!channels.length) { host.appendChild(node('div','hint','No channels in this category. Add one above.')); return; }
    channels.forEach(channel => host.appendChild(renderStreamRow(channel, market)));
    const active = state.streams.filter(activeStatus).length;
    $('multiActiveCount').textContent = `${active} / ${$('multiActiveLimit').value || 10} active · shared Qwen/Whisper`;
  }

  async function refreshQueue() {
    // The consolidated automatic trade journal is rendered by auto-execution.js.
    // There is deliberately no per-trade approve/reject control in this UI.
    return;
  }

  async function refreshAll() {
    if (state.busy) return;
    state.busy = true;
    try {
      const [catalog, status, ledger] = await Promise.all([api('/api/multi-streams/catalog'), api('/api/multi-streams/status'), api('/api/presenter/instructions?limit=100')]);
      state.channels = catalog.channels || [];
      state.streams = status.streams || [];
      state.instructions = ledger.instructions || [];
      const old = $('multiChannel').value;
      renderChannelSelect();
      if (old && $('multiChannel').querySelector(`option[value="${CSS.escape(old)}"]`)) $('multiChannel').value = old;
      renderStreams();
      if (document.activeElement !== $('multiActiveLimit')) { $('multiActiveLimit').max = String(status.hardware_ceiling || status.resource_profile?.capacity || 10); $('multiActiveLimit').value = String(status.active_limit || 10); }
      $('multiStreamCount').textContent = `${catalog.count || state.channels.length} / 50 saved`;
      $('multiActiveCount').textContent = `${status.active_count || 0} / ${status.active_limit || 10} active · CPU ${status.resource_profile?.cpu_percent ?? '—'}% · RAM free ${status.resource_profile?.memory_available_mb ?? '—'} MB · shared Qwen/Whisper`;
      await refreshQueue();
    } catch (error) {
      $('multiStreamList').replaceChildren(node('div','hint badtxt',`Multi-stream API unavailable: ${error.message}`));
    } finally { state.busy = false; }
  }

  async function startChannel(channelId, market) {
    const channel = state.channels.find(item => item.id === channelId);
    if (!channel) throw new Error('Select a saved channel first.');
    const existingStream = statusFor(channelId, market);
    const selectedUrl = channelId === $('multiChannel').value ? $('multiUrl').value.trim() : '';
    const url = existingStream?.url || selectedUrl || channel.url || '';
    if (!url) throw new Error('Paste a public YouTube channel/live URL before starting this channel.');
    const payload = {channel_id:channelId, market_type:market, url,
      underlying: channelId === $('multiChannel').value ? $('multiUnderlying').value : (channel.default_underlying || 'NIFTY'),
      mt5_symbol: channelId === $('multiChannel').value ? $('multiMt5Symbol').value.trim().toUpperCase() : (channel.default_mt5_symbol || 'XAUUSD')};
    const result = await api('/api/multi-streams/start',{method:'POST',body:JSON.stringify(payload)});
    setMessage(`${channel.name}: ${result.already_running ? 'already running' : 'worker started'} · ${result.active_count || 1}/${result.active_limit || $('multiActiveLimit').value} active.`);
    await refreshAll();
  }

  $('multiMarket').addEventListener('change', () => { state.market = $('multiMarket').value; renderChannelSelect(); renderStreams(); });
  $('multiChannel').addEventListener('change', () => {
    const channel = getSelectedChannel(); if (!channel) return;
    $('multiUrl').value = channel.url || '';
    $('multiUnderlying').value = channel.default_underlying || 'NIFTY';
    $('multiMt5Symbol').value = channel.default_mt5_symbol || 'XAUUSD';
    state.selectedChannel = channel.id;
  });
  $('multiStart').addEventListener('click', async () => {
    try { await startChannel($('multiChannel').value, $('multiMarket').value); }
    catch (error) { setMessage(error.message); }
  });
  $('multiStop').addEventListener('click', async () => {
    const channel = getSelectedChannel(); if (!channel) return setMessage('Select a channel.');
    const item = statusFor(channel.id, $('multiMarket').value);
    if (!item) return setMessage('This channel is not running.');
    try { await api(`/api/multi-streams/instances/${encodeURIComponent(item.stream_id)}/stop`,{method:'POST',body:'{}'}); setMessage(`${channel.name} stopped.`); await refreshAll(); }
    catch(error){setMessage(error.message);}
  });
  $('multiStopAll').addEventListener('click', async () => {
    if (!confirm('Stop all active livestream workers?')) return;
    try { const result = await api('/api/multi-streams/stop-all',{method:'POST',body:'{}'}); setMessage(`Stopped ${result.stopped} stream(s).`); await refreshAll(); }
    catch(error){setMessage(error.message);}
  });
  $('multiActiveLimit').addEventListener('change', async () => {
    const value = Math.max(1,Math.min(Number($('multiActiveLimit').max||10),Number($('multiActiveLimit').value||10)));
    $('multiActiveLimit').value=String(value);
    try { const result = await api('/api/multi-streams/settings',{method:'POST',body:JSON.stringify({active_limit:value})}); setMessage(`Concurrent limit set to ${result.active_limit}.`); await refreshAll(); }
    catch(error){setMessage(error.message);}
  });
  $('saveChannel').addEventListener('click', async () => {
    const name = $('newChannelName').value.trim();
    if (name.length < 2) return setMessage('Enter a channel name.');
    const body={name,categories:$('newChannelCategories').value,url:$('newChannelUrl').value.trim(),
      default_underlying:$('newChannelUnderlying').value,default_mt5_symbol:$('newChannelMt5').value.trim().toUpperCase()};
    try {
      const result=await api('/api/multi-streams/channels',{method:'POST',body:JSON.stringify(body)});
      $('newChannelName').value='';$('newChannelUrl').value='';
      setMessage(`${result.channel.name} saved · ${result.count}/50 channels.`);
      $('multiMarket').value=body.categories==='MT5'?'MT5':'NSE_OPTIONS'; await refreshAll(); $('multiChannel').value=result.channel.id;
    } catch(error){setMessage(error.message);}
  });
  $('multiStreamList').addEventListener('click', async event => {
    const control=event.target.closest('button[data-action]'); if(!control) return;
    const action=control.dataset.action;
    try {
      if(action==='select') { $('multiMarket').value=control.dataset.market; renderChannelSelect(); $('multiChannel').value=control.dataset.channelId; $('multiChannel').dispatchEvent(new Event('change')); return; }
      if(action==='start') { await startChannel(control.dataset.channelId,control.dataset.market); return; }
      if(action==='stop') { await api(`/api/multi-streams/instances/${encodeURIComponent(control.dataset.streamId)}/stop`,{method:'POST',body:'{}'}); setMessage('Stream stopped.'); await refreshAll(); return; }
      if(action==='frame') { const id=control.dataset.streamId; if(state.expandedFrames.has(id)) state.expandedFrames.delete(id); else state.expandedFrames.add(id); renderStreams(); return; }
      if(action==='remove') { if(!confirm('Remove this saved channel?')) return; await api(`/api/multi-streams/channels/${encodeURIComponent(control.dataset.channelId)}`,{method:'DELETE'}); setMessage('Channel removed.'); await refreshAll(); return; }

    } catch(error){setMessage(error.message);}
  });


  refreshAll();
  window.setInterval(refreshAll,5000);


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
      liveResultsHost.replaceChildren(node('div','hint','Checking public livestreams; prefer 500+ concurrent viewers, otherwise top five by popularity…'));
      try {
        const result = await api('/api/multi-streams/search-live', {
          method:'POST', body:JSON.stringify({query, limit:5})
        });
        discoveredLiveResults = Array.isArray(result.results) ? result.results : [];
        liveResultsHost.replaceChildren();
        if (!discoveredLiveResults.length) {
          liveResultsHost.appendChild(node('div','hint','No currently live public videos were found for this query. Try another preset or custom query. Scheduled and replay videos are intentionally excluded.'));
        }
        discoveredLiveResults.forEach((item,index) => {
          const row = node('div','multi-stream-row');
          row.appendChild(node('b','multi-stream-name',item.title));
          row.appendChild(node('div','multi-stream-meta',`${item.channel_name} · LIVE NOW · ${item.live_viewers == null ? 'live viewers unavailable' : item.live_viewers.toLocaleString() + ' concurrent viewers'} · ${item.selection_reason || 'popularity ranked'} · popularity rank #${item.popularity_rank || index + 1}`));
          const actions = node('div','multi-stream-actions');
          const open = document.createElement('a'); open.className='link'; open.href=item.video_url; open.target='_blank'; open.rel='noopener noreferrer'; open.textContent='Open livestream';
          actions.appendChild(open);
          actions.appendChild(button('Save channel','secondary','save-live',{index}));
          row.appendChild(actions);
          liveResultsHost.appendChild(row);
        });
        setMessage(`${result.count || 0} current LIVE result(s) for: ${query} · ${result.fallback_used ? "popularity fallback" : "500+ viewer filter"}`);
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
      const activeLimit = state.active_limit || state.resource_profile?.capacity || 10;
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
      (state.latest_results || []).slice(0,10).forEach(item => {
        const row = node('div','multi-stream-row');
        row.appendChild(node('b','multi-stream-name',item.title || 'YouTube livestream'));
        row.appendChild(node('div','multi-stream-meta',`${item.channel_name || 'Unknown channel'} · ${item.market_type || 'UNCLASSIFIED'} · ${item.live_viewers == null ? 'viewers unknown' : item.live_viewers.toLocaleString() + ' live viewers'} · ${item.selection_reason || 'popularity ranked'} · ${item.search_query || ''} · ${item.catalogued ? 'saved' : 'not catalogued'}`));
        if (item.video_url && /^https:\/\//i.test(item.video_url)) {
          const link = document.createElement('a'); link.className='link'; link.href=item.video_url; link.target='_blank'; link.rel='noopener noreferrer'; link.textContent='Open current livestream'; row.appendChild(link);
        }
        lines.push(row);
      });
      if (state.last_scan_errors && state.last_scan_errors.length) {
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
    } catch (error) { autoDiscoveryHost.replaceChildren(node('div','hint badtxt','Automatic discovery status unavailable: ' + error.message)); }
  }
  refreshAutoDiscoveryState();
  setInterval(refreshAutoDiscoveryState, 60000);
})();
