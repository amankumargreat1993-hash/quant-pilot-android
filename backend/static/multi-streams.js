/* Isolated dashboard controls for up to 50 saved channels and 8 active stream instances. */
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
  const activeStatus = item => item && !['STOPPED','ERROR'].includes(item.status) && item.pid_alive;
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
      const detail = `AI ${item.ai_connected ? 'connected' : 'connecting'} · frames ${Number(item.frames_uploaded || 0)} · audio chunks ${Number(item.audio_chunks || 0)} · heartbeat ${item.heartbeat_age_seconds == null ? '—' : `${item.heartbeat_age_seconds}s ago`}`;
      card.appendChild(node('div', 'multi-stream-meta', detail));
      const decision = `${item.last_decision || 'WAIT'} · reading confidence ${Number(item.last_confidence || 0)}%`;
      card.appendChild(node('div', `multi-decision ${item.last_decision === 'REVIEW_SIGNAL' ? 'goodtxt' : item.last_decision === 'NO_TRADE' ? 'badtxt' : ''}`, decision));
      if (item.last_error) card.appendChild(node('div', 'multi-stream-meta badtxt', item.last_error));
      if (item.last_review?.signal) {
        const signal = item.last_review.signal;
        const summary = market === 'MT5'
          ? `${signal.symbol || '—'} ${signal.direction || '—'} · Entry ${signal.entry ?? '—'} · SL ${signal.stop_loss ?? '—'} · TP ${signal.target ?? '—'}`
          : `${signal.underlying || '—'} ${signal.option_type || '—'} ${signal.strike || '—'} · Entry ${signal.entry ?? '—'} · SL ${signal.stop_loss ?? '—'} · TP ${signal.target ?? '—'}`;
        card.appendChild(node('div', 'multi-stream-meta', summary));
      }
      if (item.latest_transcript) card.appendChild(node('div', 'multi-stream-meta', `Transcript: ${item.latest_transcript.slice(-320)}`));
      if (item.frame_found && state.expandedFrames.has(item.stream_id)) {
        const frame = document.createElement('img'); frame.className = 'multi-frame'; frame.alt = `${channel.name} latest independent frame`;
        frame.loading = 'lazy'; frame.src = `/api/multi-streams/instances/${encodeURIComponent(item.stream_id)}/frame.jpg?seq=${encodeURIComponent(item.frame_sequence)}`;
        card.appendChild(frame);
      }
    }

    const actions = node('div', 'multi-stream-actions');
    if (active) actions.appendChild(button('Stop', 'danger', 'stop', {streamId:item.stream_id}));
    if (active && item?.frame_found) actions.appendChild(button(state.expandedFrames.has(item.stream_id) ? 'Hide frame' : 'Show frame', 'secondary', 'frame', {streamId:item.stream_id}));
    else actions.appendChild(button(url ? 'Start' : 'Add URL', 'secondary', url ? 'start' : 'select', {channelId:channel.id, market}));
    if (url) {
      const link = document.createElement('a'); link.className = 'link'; link.href = url; link.target = '_blank'; link.rel = 'noopener noreferrer'; link.textContent = 'Open YouTube';
      actions.appendChild(link);
    }
    const presenterEntry = market === 'MT5'
      ? state.instructions.find(instruction => instruction.session_id === item?.stream_id &&
          instruction.market_type === 'MT5' && instruction.command_type === 'ENTRY' && instruction.status === 'VALIDATED')
      : null;
    if (presenterEntry) {
      actions.appendChild(button('Queue presenter call for MT5 DEMO', 'primary', 'queue', {
        streamId:item.stream_id, instructionId:presenterEntry.id
      }));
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
    $('multiActiveCount').textContent = `${active} / ${$('multiActiveLimit').value || 4} active`;
  }

  async function refreshQueue() {
    if (state.queueBusy) return;
    state.queueBusy = true;
    try {
      const [queue, bridge] = await Promise.all([api('/api/mt5/signals'), api('/api/mt5/status')]);
      const host = $('mt5SignalQueue'); host.replaceChildren();
      const counts = queue.signals.length;
      if (!counts) host.appendChild(node('div','hint','No MT5 signals queued. Only a validated presenter ENTRY can be queued; AI review cards are advisory only.'));
      queue.signals.forEach(item => {
        const box = node('div','mt5-queue-item');
        box.appendChild(node('b','',`${item.symbol} ${item.direction} · ${item.status} · ${item.mode}`));
        box.appendChild(node('div','hint',`Entry ${item.entry} · SL ${item.stop_loss} · TP ${item.target} · confidence ${item.confidence}% · ${item.channel_name || 'MT5 stream'}`));
        if (item.status === 'PENDING_APPROVAL') {
          const row = node('div','multi-stream-actions');
          row.append(button('Approve DEMO','primary','approve',{signalId:item.id}),button('Reject','danger','reject',{signalId:item.id}));
          box.appendChild(row);
        }
        if (item.result) box.appendChild(node('div','hint',`Terminal result: ${JSON.stringify(item.result)}`));
        host.appendChild(box);
      });
      const connected = !!bridge.bridge_connected;
      $('mt5BridgeState').textContent = connected ? `IC Markets MT5 online · ${bridge.account_mode || 'account'}` : 'Bridge not connected';
      $('mt5BridgeState').classList.toggle('green', connected);
      $('mt5BridgeNote').textContent = connected
        ? `Terminal ${bridge.terminal_login || '—'} · ${bridge.terminal_server || 'IC Markets'} · symbol ${bridge.symbol || '—'}. DEMO execution only; REAL release=${bridge.real_execution_released ? 'enabled' : 'locked'}.`
        : 'Connect the IC Markets MT5 desktop terminal / VPS bridge. Android MT5 is a monitoring app; it cannot run Expert Advisors.';
    } catch (error) {
      $('mt5BridgeState').textContent = 'Bridge status unavailable';
      $('mt5BridgeNote').textContent = error.message;
    } finally { state.queueBusy = false; }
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
      if (document.activeElement !== $('multiActiveLimit')) $('multiActiveLimit').value = String(status.active_limit || 4);
      $('multiStreamCount').textContent = `${catalog.count || state.channels.length} / 50 saved`;
      $('multiActiveCount').textContent = `${status.active_count || 0} / ${status.active_limit || 4} active`;
      await refreshQueue();
    } catch (error) {
      $('multiStreamList').replaceChildren(node('div','hint badtxt',`Multi-stream API unavailable: ${error.message}`));
    } finally { state.busy = false; }
  }

  async function startChannel(channelId, market) {
    const channel = state.channels.find(item => item.id === channelId);
    if (!channel) throw new Error('Select a saved channel first.');
    const url = channelId === $('multiChannel').value ? $('multiUrl').value.trim() : (channel.url || '');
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
    const value = Math.max(1,Math.min(8,Number($('multiActiveLimit').value||4)));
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
      if(action==='queue') {
        const stream=state.streams.find(item=>item.stream_id===control.dataset.streamId);
        const instruction=state.instructions.find(item=>item.id===control.dataset.instructionId &&
          item.session_id===control.dataset.streamId && item.status==='VALIDATED' && item.command_type==='ENTRY' && item.market_type==='MT5');
        if(!stream || !instruction) throw new Error('The exact validated MT5 presenter instruction is no longer available. Refresh the stream and review the ledger.');
        const payload={source_session_id:stream.stream_id,source_instruction_id:instruction.id};
        const result=await api('/api/mt5/signals',{method:'POST',body:JSON.stringify(payload)});
        setMessage(`Presenter instruction sent to MT5 DEMO approval queue (${result.signal_id.slice(0,8)}). No trade sent yet.`); await refreshQueue();
      }
    } catch(error){setMessage(error.message);}
  });
  $('mt5SignalQueue').addEventListener('click', async event => {
    const control=event.target.closest('button[data-action]'); if(!control) return;
    try {
      const id=encodeURIComponent(control.dataset.signalId);
      if(control.dataset.action==='approve') {
        await api(`/api/mt5/signals/${id}/approve`,{method:'POST',body:JSON.stringify({mode:'DEMO'})});
        setMessage('Signal approved for IC Markets MT5 DEMO terminal only.');
      } else if(control.dataset.action==='reject') {
        await api(`/api/mt5/signals/${id}/reject`,{method:'POST',body:'{}'}); setMessage('MT5 signal rejected.');
      }
      await refreshQueue();
    } catch(error){setMessage(error.message);}
  });

  refreshAll();
  window.setInterval(refreshAll,2500);
})();
