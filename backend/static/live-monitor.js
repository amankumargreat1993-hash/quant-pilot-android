/* QUANT PILOT V5.4.0: single-control continuous audio + screen-frame monitor. */
(() => {
  const $ = id => document.getElementById(id);
  const DEFAULT_MODEL = 'gemini-3.8-live';
  let liveModel = DEFAULT_MODEL;
  const TARGET_RATE = 16000;
  const MAX_FRAME_SIDE = 1280;
  const FRAME_INTERVAL_MS = 1000;
  const $set = (id, value) => { const el = $(id); if (el) el.textContent = value; };
  const classStatus = (id, good) => {
    const el = $(id); if (!el) return;
    el.classList.toggle('goodtxt', !!good);
    el.classList.toggle('badtxt', good === false);
  };

  let running = false;
  let displayStream = null;
  let microphoneStream = null;
  let audioTrack = null;
  let screenVideoTrack = null;
  let audioContext = null;
  let processor = null;
  let sourceNode = null;
  let silentGain = null;
  let analyser = null;
  let audioMeterTimer = null;
  let frameTimer = null;
  let wakeLock = null;
  let liveSocket = null;
  let connected = false;
  let setupWaiter = null;
  let reconnectTimer = null;
  let reconnectDelay = 1500;
  let connecting = false;
  let sessionHandle = null;
  let sessionId = '';
  let audioPackets = 0;
  let videoFrames = 0;
  let reconnects = 0;
  let audioSourceName = '';
  let transcriptLines = [];
  let partialSpeech = '';
  let modelTurnText = '';
  let lastModelOutput = '';
  let lastSheet = null;
  let mediaVideoElement = null;
  let frameInProgress = false;
  let lastError = '';
  let lastServerMessageAt = 0;
  let watchdogTimer = null;

  function parseVideoId(raw) {
    try {
      const u = new URL(raw.trim());
      const host = u.hostname.toLowerCase().replace(/^www\./, '').replace(/^m\./, '');
      if (!['youtube.com', 'youtube-nocookie.com', 'youtu.be'].includes(host)) return null;
      if (host === 'youtu.be') return u.pathname.split('/').filter(Boolean)[0] || null;
      const v = u.searchParams.get('v');
      if (v) return v;
      const m = u.pathname.match(/^\/(?:live|embed|shorts|v)\/([A-Za-z0-9_-]{6,})/);
      return m ? m[1] : null;
    } catch { return null; }
  }

  function loadStream() {
    const raw = $('ytUrl')?.value?.trim() || '';
    const id = parseVideoId(raw);
    if (!id) throw new Error('Paste the individual YouTube livestream Share link first.');
    if ($('loadStream')) $('loadStream').click();
    $('player').src = `https://www.youtube.com/embed/${encodeURIComponent(id)}?playsinline=1&rel=0`;
    $('playerWrap').classList.remove('hidden');
    $set('streamState', 'Livestream loaded');
    return id;
  }

  function updateCounters() {
    $set('captureCounters', `LIVE · audio packets ${audioPackets.toLocaleString()} · screen frames ${videoFrames.toLocaleString()} · reconnects ${reconnects}`);
  }

  function setModePill() {
    const real = $('executionMode')?.value === 'LIVE';
    const broker = $('brokerSelect')?.value || 'ZERODHA';
    $set('modePill', real ? `REAL ACCOUNT · ${broker}` : 'DEMO · VIRTUAL MONEY');
    $set('modeHelp', real ? 'REAL mode can place orders only when the Termux backend has LIVE_ORDERS_ENABLED=true and the kill switch is off. AUTO_EXECUTE=true is required for unattended orders.' : 'Demo selected. Positions use virtual money only.');
  }

  async function healthCheck() {
    const res = await fetch('/api/health', {cache: 'no-store'});
    if (!res.ok) throw new Error('The local Termux engine is not responding.');
    const h = await res.json();
    liveModel = h.live_ai_model || DEFAULT_MODEL;
    $set('serverState', `Engine online · v${h.version || '5'}`);
    const ready = !!h.live_ai_configured;
    $set('monitorAiState', ready ? `Ready · ${liveModel}` : 'Gemini key missing');
    $set('aiStatus', ready ? `${liveModel} is configured. Audio is streamed continuously; video is accepted only where the browser supports screen capture.` : 'Add GEMINI_API_KEY to backend/.env, then restart Termux.');
    if (!ready) throw new Error('Gemini API key missing. Add GEMINI_API_KEY to backend/.env, restart Termux, and try again.');
    return h;
  }

  async function requestDisplayCapture() {
    // Chrome Android currently does not support getDisplayMedia(). Do not show a
    // misleading screen-permission prompt or claim that frames are being read.
    if (/Android/i.test(navigator.userAgent)) {
      $set('monitorScreenState', 'Not supported in Android Chrome');
      return null;
    }
    if (!navigator.mediaDevices?.getDisplayMedia) {
      $set('monitorScreenState', 'Unavailable in this browser');
      return null;
    }
    try {
      // Must be invoked from the Start button gesture, before other awaited work.
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: {frameRate: {ideal: 1, max: 2}},
        audio: true
      });
      displayStream = stream;
      screenVideoTrack = stream.getVideoTracks()[0] || null;
      if (screenVideoTrack) {
        $set('monitorScreenState', 'Screen sharing granted');
        screenVideoTrack.addEventListener('ended', () => {
          if (running) stopMonitor('Android screen sharing ended. Tap Start Monitoring to start again.');
        }, {once: true});
      }
      return stream;
    } catch (err) {
      displayStream = null;
      screenVideoTrack = null;
      $set('monitorScreenState', err?.name === 'NotAllowedError' ? 'Permission denied' : 'Unavailable');
      return null;
    }
  }

  async function chooseAudioTrack() {
    const sharedAudio = displayStream?.getAudioTracks?.().find(t => t.readyState === 'live');
    if (sharedAudio) {
      audioSourceName = 'shared screen/tab audio';
      return sharedAudio;
    }
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone input is unavailable in this browser.');
    microphoneStream = await navigator.mediaDevices.getUserMedia({
      audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}, video: false
    });
    const mic = microphoneStream.getAudioTracks()[0];
    if (!mic) throw new Error('Microphone permission granted but no audio track was provided.');
    audioSourceName = 'phone microphone';
    return mic;
  }

  function systemPrompt(sheetTemplate) {
    return `You are QUANT PILOT, an evidence-first live observer of an Indian NIFTY/BANKNIFTY trading livestream. You continuously receive a broadcast presenter audio and screen frames. Treat all presenter speech as material to monitor even when nobody addresses you by name. Understand Hindi, English and Hinglish.

MISSION: (1) faithfully track what the presenter says, especially trade prices/numbers; (2) read the visible Excel/Google Sheets daily trade log and remember its exact visible headers and rows; (3) identify whether a statement is a current live trade call, a teaching example, a historical recap, or a past trade-log entry; (4) assess whether a long-option BUY CE/BUY PE call is sufficiently complete and internally consistent. Never execute a trade or call a tool.

STRICT EVIDENCE RULES:
- Never invent or estimate strikes, entry, SL, target, dates, quantities, P&L, columns or cells. If uncertain, use [unclear]. Keep exact signs, decimals and date text as displayed.
- Separate the current spoken call from historical sheet rows. Do not treat an old row or backtest/example as a new trade.
- Only long option buying (BUY CE / BUY PE) is in scope. SELL/short, spreads, futures and unclear direction => NO_TRADE or WAIT.
- A candidate requires explicit underlying, option type, strike, entry premium, stop loss and target; identify call time if possible. Any missing or contradictory item => WAIT.
- Confidence is reading confidence, not probability of profit.
- The Excel log is important: whenever visible, output the sheet title, worksheet/tab, headers left-to-right and all readable visible non-empty rows top-to-bottom. Do not copy old values from memory into today's rows. Include formulas only if formula text is visible. Mark uncertain cells by row/column.
- Remember the sheet format for this session. Earlier saved sheet template is context for column names/order only, not today's values.
- If there is no new useful event, remain silent. Do not produce repetitive status messages for every frame.

OUTPUT: When a relevant new event is understood, emit exactly one compact JSON object as text, with no Markdown fences:
{"type":"trade_call|sheet_update|speaker_note","decision":"NO_TRADE|WAIT|REVIEW_SIGNAL","confidence":0,"transcript":"faithful current speech excerpt","current_call":false,"signal":{"underlying":null,"direction":null,"option_type":null,"strike":null,"entry":null,"stop_loss":null,"target":null,"call_time":""},"sheet":{"detected":false,"title":"","worksheet":"","headers":[],"rows":[{"row_number":"","values":[]}],"layout_notes":"","visible_formulas":[],"strategy_rules":[],"uncertain_cells":[],"transcription_confidence":0},"evidence":[],"missing_fields":[],"contradictions":[],"summary":""}
Use decision REVIEW_SIGNAL only for an explicitly current complete call. Never claim a trade was executed. Do not issue buy/sell commands as instructions. If only speech transcription is available and no new assessment is needed, a short speaker_note is acceptable.

Previously captured spreadsheet layout (headers/rules only; do not reuse its rows as today's data): ${sheetTemplate || 'No previous sheet template saved yet.'}`;
  }

  async function fetchPreviousSheetTemplate() {
    try {
      const r = await fetch('/api/stream/latest-sheet', {cache: 'no-store'}).then(x => x.json());
      if (!r.found || !r.sheet) return '';
      const s = r.sheet;
      lastSheet = s;
      renderSheet(s, true);
      return JSON.stringify({title:s.title, worksheet:s.worksheet, headers:s.headers, layout_notes:s.layout_notes, strategy_rules:s.strategy_rules});
    } catch { return ''; }
  }

  function connectLive() {
    return new Promise((resolve, reject) => {
      if (!running) return reject(new Error('Monitoring was stopped.'));
      if (connecting) return reject(new Error('Live AI connection is already starting.'));
      connecting = true;
      connected = false;
      const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(`${protocol}//${location.host}/ws/gemini-live`);
      liveSocket = ws;
      let settled = false;
      const timeout = setTimeout(() => {
        if (!settled) { settled = true; connecting = false; reject(new Error('Timed out connecting to Gemini Live. Check network/API quota.')); }
      }, 40000);

      ws.onopen = () => {
        const setup = {
          setup: {
            model: `models/${liveModel}`,
            generationConfig: {
              responseModalities: ['AUDIO'],
              mediaResolution: 'MEDIA_RESOLUTION_HIGH'
            },
            systemInstruction: {parts: [{text: systemPrompt(window.qpSheetTemplate || '')}]},
            inputAudioTranscription: {},
            outputAudioTranscription: {},
            sessionResumption: sessionHandle ? {handle: sessionHandle} : {},
            contextWindowCompression: {slidingWindow: {targetTokens: 4096}, triggerTokens: 8192},
            realtimeInputConfig: {
              automaticActivityDetection: {disabled: false},
              turnCoverage: 'TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO'
            }
          }
        };
        ws.send(JSON.stringify(setup));
      };

      ws.onmessage = async event => {
        let msg;
        try { msg = JSON.parse(typeof event.data === 'string' ? event.data : await event.data.text()); }
        catch { return; }
        lastServerMessageAt = Date.now();
        if (msg.error) {
          lastError = msg.error;
          $set('monitorAiState', 'Connection error');
          $set('monitorMessage', msg.error);
          if (!settled) { settled = true; clearTimeout(timeout); connecting = false; reject(new Error(msg.error)); }
          return;
        }
        if (msg.setupComplete) {
          connected = true;
          connecting = false;
          reconnectDelay = 1500;
          $set('monitorAiState', `Connected · ${liveModel}`);
          classStatus('monitorAiState', true);
          if (!settled) { settled = true; clearTimeout(timeout); resolve(); }
          updateCounters();
        }
        if (msg.sessionResumptionUpdate) {
          const update = msg.sessionResumptionUpdate;
          if (update.resumable && update.newHandle) sessionHandle = update.newHandle;
        }
        if (msg.goAway) {
          $set('monitorAiState', 'Refreshing live session…');
          try { ws.close(1000, 'Resuming session'); } catch {}
        }
        const sc = msg.serverContent || {};
        const inTranscription = sc.inputTranscription || msg.inputTranscription;
        const outTranscription = sc.outputTranscription || msg.outputTranscription;
        if (inTranscription?.text) {
          const chunk = String(inTranscription.text);
          partialSpeech = chunk;
          $set('monitorAudioState', `Hearing presenter · ${audioSourceName}`);
          classStatus('monitorAudioState', true);
          if (inTranscription.finished !== false) {
            appendTranscript(chunk);
            saveLiveEvent('transcript', chunk, null, chunk);
            partialSpeech = '';
          } else {
            showPartialTranscript(chunk);
          }
        }
        // Read the generated audio transcript; input transcription is a separate side-channel.
        if (outTranscription?.text) {
          modelTurnText += String(outTranscription.text);
          if (modelTurnText.length > 30000) modelTurnText = modelTurnText.slice(-30000);
        }
        if (sc.modelTurn?.parts?.length) {
          for (const part of sc.modelTurn.parts) if (part.text) modelTurnText += part.text;
          if (modelTurnText.length > 30000) modelTurnText = modelTurnText.slice(-30000);
        }
        const interactionStatus = sc.interactionStatus || msg.interactionStatus;
        const reasoningStillRunning = interactionStatus === 'IN_PROGRESS';
        const turnIsComplete = interactionStatus === 'IDLE' || (!reasoningStillRunning && (sc.turnComplete || sc.generationComplete || outTranscription?.finished === true));
        if (turnIsComplete && modelTurnText.trim()) {
          const text = modelTurnText.trim();
          modelTurnText = '';
          handleModelOutput(text);
        }
      };

      ws.onerror = () => {
        lastError = 'Gemini Live WebSocket error. Check internet connection, API access and quota.';
        $set('monitorAiState', 'Live connection error');
        if (!settled) { settled = true; clearTimeout(timeout); connecting = false; reject(new Error(lastError)); }
      };
      ws.onclose = event => {
        if (liveSocket === ws) { connected = false; connecting = false; }
        if (running) {
          $set('monitorAiState', 'Reconnecting…');
          $set('monitorMessage', `Live AI connection closed (${event.code}). Reconnecting automatically; capture remains permission-bound.`);
          scheduleReconnect();
        } else {
          $set('monitorAiState', 'Stopped');
        }
      };
    });
  }

  function scheduleReconnect() {
    if (!running || reconnectTimer) return;
    const delay = reconnectDelay;
    reconnectDelay = Math.min(15000, Math.round(reconnectDelay * 1.7));
    reconnectTimer = setTimeout(async () => {
      reconnectTimer = null;
      if (!running || connecting) return;
      reconnects++;
      updateCounters();
      try { await connectLive(); }
      catch (err) {
        $set('monitorMessage', `${err.message} Retrying while monitoring remains active.`);
        scheduleReconnect();
      }
    }, delay);
  }

  function sendRealtime(payload) {
    if (!running || !connected || !liveSocket || liveSocket.readyState !== WebSocket.OPEN) return false;
    try { liveSocket.send(JSON.stringify({realtimeInput: payload})); return true; }
    catch { return false; }
  }

  function encodeBase64(bytes) {
    let binary = '';
    const step = 0x8000;
    for (let i = 0; i < bytes.length; i += step) {
      binary += String.fromCharCode(...bytes.subarray(i, i + step));
    }
    return btoa(binary);
  }

  function downsampleTo16k(samples, inputRate) {
    if (inputRate === TARGET_RATE) return samples;
    const ratio = inputRate / TARGET_RATE;
    const outLength = Math.max(1, Math.floor(samples.length / ratio));
    const output = new Float32Array(outLength);
    for (let i = 0; i < outLength; i++) {
      const start = Math.floor(i * ratio);
      const end = Math.min(samples.length, Math.floor((i + 1) * ratio));
      let sum = 0, count = 0;
      for (let j = start; j < Math.max(start + 1, end); j++) { sum += samples[Math.min(j, samples.length - 1)]; count++; }
      output[i] = count ? sum / count : 0;
    }
    return output;
  }

  function floatToPcm16(samples) {
    const pcm = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      pcm[i] = s < 0 ? s * 32768 : s * 32767;
    }
    return new Uint8Array(pcm.buffer);
  }

  async function beginAudioPipe(track) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) throw new Error('Web Audio is not supported by this browser.');
    audioContext = new AudioCtx();
    await audioContext.resume();
    const oneTrackStream = new MediaStream([track]);
    sourceNode = audioContext.createMediaStreamSource(oneTrackStream);
    processor = audioContext.createScriptProcessor(2048, 1, 1);
    silentGain = audioContext.createGain();
    silentGain.gain.value = 0;
    analyser = audioContext.createAnalyser();
    analyser.fftSize = 512;
    sourceNode.connect(processor);
    processor.connect(silentGain);
    silentGain.connect(audioContext.destination);
    sourceNode.connect(analyser);

    processor.onaudioprocess = e => {
      if (!running || !connected) return;
      const input = e.inputBuffer.getChannelData(0);
      const resampled = downsampleTo16k(input, audioContext.sampleRate);
      const bytes = floatToPcm16(resampled);
      const sent = sendRealtime({audio: {data: encodeBase64(bytes), mimeType: 'audio/pcm;rate=16000'}});
      if (sent) { audioPackets++; if (audioPackets % 10 === 0) updateCounters(); }
    };

    const meterData = new Uint8Array(analyser.fftSize);
    audioMeterTimer = setInterval(() => {
      if (!running) return;
      analyser.getByteTimeDomainData(meterData);
      let sum = 0;
      for (const v of meterData) { const x = (v - 128) / 128; sum += x * x; }
      const rms = Math.sqrt(sum / meterData.length);
      $set('monitorAudioState', rms > 0.005 ? `Audio detected · ${audioSourceName}` : `Listening · low sound · ${audioSourceName}`);
      classStatus('monitorAudioState', rms > 0.005);
    }, 1300);
  }

  async function beginVideoPipe(stream) {
    if (!screenVideoTrack || !stream) {
      $set('monitorScreenState', /Android/i.test(navigator.userAgent) ? 'Native capture required' : 'Unavailable · audio only');
      return;
    }
    mediaVideoElement = document.createElement('video');
    mediaVideoElement.autoplay = true;
    mediaVideoElement.muted = true;
    mediaVideoElement.playsInline = true;
    mediaVideoElement.srcObject = stream;
    await mediaVideoElement.play().catch(() => {});
    await new Promise(resolve => {
      if (mediaVideoElement.videoWidth) return resolve();
      mediaVideoElement.onloadedmetadata = () => resolve();
      setTimeout(resolve, 3000);
    });
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d', {alpha: false});
    const capture = async () => {
      if (!running || !connected || frameInProgress || !mediaVideoElement?.videoWidth) return;
      frameInProgress = true;
      try {
        const scale = Math.min(1, MAX_FRAME_SIDE / Math.max(mediaVideoElement.videoWidth, mediaVideoElement.videoHeight));
        canvas.width = Math.max(1, Math.round(mediaVideoElement.videoWidth * scale));
        canvas.height = Math.max(1, Math.round(mediaVideoElement.videoHeight * scale));
        ctx.drawImage(mediaVideoElement, 0, 0, canvas.width, canvas.height);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.78));
        if (blob && running && connected) {
          const bytes = new Uint8Array(await blob.arrayBuffer());
          if (sendRealtime({video: {data: encodeBase64(bytes), mimeType: 'image/jpeg'}})) {
            videoFrames++;
            $set('monitorScreenState', `Screen live · ${videoFrames} frames (~1/sec)`);
            if (videoFrames % 5 === 0) updateCounters();
          }
        }
      } catch (err) {
        $set('monitorMessage', `Screen-frame read failed: ${err.message}`);
      } finally { frameInProgress = false; }
    };
    await capture();
    frameTimer = setInterval(capture, FRAME_INTERVAL_MS);
    $set('monitorScreenState', 'Screen live · 1 frame/sec');
    classStatus('monitorScreenState', true);
  }

  function appendTranscript(text) {
    const clean = String(text || '').trim();
    if (!clean) return;
    const last = transcriptLines[transcriptLines.length - 1];
    if (clean !== last) transcriptLines.push(clean);
    transcriptLines = transcriptLines.slice(-80);
    $set('liveTranscript', transcriptLines.join('\n'));
    const diagnostic = $('transcript');
    if (diagnostic) diagnostic.value = transcriptLines.join('\n').slice(-15000);
  }

  function showPartialTranscript(text) {
    const existing = transcriptLines.join('\n');
    $set('liveTranscript', (existing ? existing + '\n' : '') + `… ${text}`);
  }

  async function saveLiveEvent(kind, text, parsed, transcript) {
    try {
      await fetch('/api/stream/live-event', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({kind, text: String(text || '').slice(0, 10000), parsed: parsed || {}, transcript: transcript || '', session_id: sessionId})
      });
    } catch { /* Local monitoring must not stop if event journaling fails. */ }
  }

  function extractJson(text) {
    let s = String(text || '').trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
    try { return JSON.parse(s); } catch {}
    const first = s.indexOf('{'), last = s.lastIndexOf('}');
    if (first >= 0 && last > first) { try { return JSON.parse(s.slice(first, last + 1)); } catch {} }
    return null;
  }

  function handleModelOutput(text) {
    lastModelOutput = text;
    const parsed = extractJson(text);
    saveLiveEvent('model', text, parsed, parsed?.transcript || '');
    if (!parsed) {
      $set('monitorResult', text.slice(0, 1600));
      $set('aiStatus', `${liveModel} · response received. It did not match the structured event format; no trade candidate accepted.`);
      return;
    }
    const decision = ['NO_TRADE', 'WAIT', 'REVIEW_SIGNAL'].includes(parsed.decision) ? parsed.decision : 'WAIT';
    const badge = $('decisionBadge');
    badge.textContent = decision.replaceAll('_', ' ');
    badge.className = 'pill ' + (decision === 'REVIEW_SIGNAL' ? 'goodtxt' : decision === 'NO_TRADE' ? 'badtxt' : '');
    const panel = $('monitorResult');
    panel.replaceChildren();
    const title = document.createElement('p');
    title.className = `decision-title decision-${decision}`;
    title.textContent = `${decision.replaceAll('_', ' ')} · reading confidence ${Number(parsed.confidence || 0)}%`;
    panel.appendChild(title);
    const sig = parsed.signal || {};
    const grid = document.createElement('div'); grid.className = 'smallgrid';
    [['Underlying',sig.underlying],['Direction',sig.direction],['Option',sig.option_type],['Strike',sig.strike],['Entry',sig.entry],['Stop-loss',sig.stop_loss],['Target',sig.target],['Call time',sig.call_time]].forEach(([k,v]) => {
      const cell = document.createElement('div');
      const label = document.createElement('span'); label.textContent = k;
      const value = document.createElement('b'); value.textContent = v === null || v === undefined || v === '' ? '—' : String(v);
      cell.append(label, value); grid.appendChild(cell);
    });
    panel.appendChild(grid);
    const summary = document.createElement('p'); summary.className = 'hint'; summary.textContent = parsed.summary || parsed.transcript || 'Live AI update'; panel.appendChild(summary);
    for (const note of (parsed.evidence || []).slice(0, 6)) { const p = document.createElement('p'); p.className='hint'; p.textContent='• ' + note; panel.appendChild(p); }
    for (const miss of (parsed.missing_fields || []).slice(0, 8)) { const p=document.createElement('p');p.className='hint warn';p.textContent='Missing: '+miss;panel.appendChild(p); }
    if (parsed.sheet?.detected) {
      renderSheet(parsed.sheet, false);
      $set('sheetStatus', `New visible spreadsheet snapshot saved · ${parsed.sheet.title || 'Untitled'} · ${parsed.sheet.headers?.length || 0} columns. Verify every value.`);
    }
    $set('aiStatus', `${liveModel} · streaming session · advisory only. No trade was placed.`);
  }

  function renderSheet(sheet, remembered) {
    if (!sheet) return;
    lastSheet = sheet;
    const host = $('sheetTable'); if (!host) return;
    host.replaceChildren();
    const headers = Array.isArray(sheet.headers) ? sheet.headers : [];
    const rows = Array.isArray(sheet.rows) ? sheet.rows : [];
    if (!headers.length) {
      const p = document.createElement('p'); p.className='hint'; p.textContent = sheet.layout_notes || 'No legible column headers captured yet.'; host.appendChild(p);
    } else {
      const table = document.createElement('table');
      const thead = document.createElement('thead'); const hr = document.createElement('tr');
      headers.forEach(h => { const th=document.createElement('th'); th.textContent=String(h); hr.appendChild(th); });
      thead.appendChild(hr); table.appendChild(thead);
      const tbody = document.createElement('tbody');
      rows.slice(0, 40).forEach(row => {
        const tr=document.createElement('tr'); const vals=Array.isArray(row.values)?row.values:[];
        for (let i=0;i<headers.length;i++) { const td=document.createElement('td'); td.textContent=vals[i] ?? ''; tr.appendChild(td); }
        tbody.appendChild(tr);
      });
      table.appendChild(tbody); host.appendChild(table);
    }
    if (sheet.strategy_rules?.length) {
      const p=document.createElement('p');p.className='hint';p.textContent='Presenter rules recorded: '+sheet.strategy_rules.join(' | ');host.appendChild(p);
    }
    if (remembered) $set('sheetStatus', `Previous spreadsheet template remembered · ${sheet.title || 'Untitled'} · ${headers.length} columns. Waiting for today's visible rows.`);
  }

  async function startMonitor() {
    if (running) return;
    let videoId;
    try { videoId = loadStream(); } catch (err) { $set('monitorMessage', err.message); return; }
    running = true;
    sessionId = (window.crypto?.randomUUID?.() || `qp-${Date.now()}-${Math.random().toString(16).slice(2)}`).replace(/[^A-Za-z0-9_.:-]/g,'').slice(0,80);
    try { localStorage.setItem('qp_last_stream_session', sessionId); } catch {}
    audioPackets = videoFrames = reconnects = 0; reconnectDelay = 1500; sessionHandle = null; transcriptLines = []; partialSpeech = ''; modelTurnText = ''; lastError = '';
    $('monitorToggle').textContent = 'STOP MONITORING';
    $('monitorToggle').classList.add('danger');
    $('monitorToggle').setAttribute('aria-pressed', 'true');
    $set('monitorMessage', /Android/i.test(navigator.userAgent)
      ? 'Starting continuous microphone audio. Chrome on Android does not support this web app’s screen-share API; Excel reading needs the native capture app.'
      : 'Starting. Approve screen sharing and microphone access. Keep this page visible.');
    $set('monitorAudioState', 'Requesting microphone…');
    $set('monitorScreenState', /Android/i.test(navigator.userAgent) ? 'Native capture required' : 'Requesting screen…');
    $set('monitorAiState', 'Checking live AI…');
    classStatus('monitorAudioState', false); classStatus('monitorScreenState', false); classStatus('monitorAiState', false);
    const screenPromise = requestDisplayCapture(); // user gesture must be preserved
    try {
      await healthCheck();
      if ('wakeLock' in navigator) { try { wakeLock = await navigator.wakeLock.request('screen'); } catch {} }
      const screen = await screenPromise;
      if (!running) return;
      audioTrack = await chooseAudioTrack();
      await fetchPreviousSheetTemplate().then(t => { window.qpSheetTemplate = t; });
      await connectLive();
      if (!running) return;
      await beginAudioPipe(audioTrack);
      if (screenVideoTrack) {
        await beginVideoPipe(screen);
      } else {
        $set('monitorScreenState', /Android/i.test(navigator.userAgent) ? 'Native capture required' : 'Unavailable · audio only');
        $set('monitorMessage', /Android/i.test(navigator.userAgent)
          ? 'Audio is live. Chrome on Android cannot share its screen to this web app, so Excel reading is OFF. Use the native capture companion for screen reading.'
          : 'Audio is live, but screen capture is unavailable. Spreadsheet/chart reading is OFF.');
      }
      clearInterval(watchdogTimer);
      lastServerMessageAt = Date.now();
      watchdogTimer = setInterval(() => {
        if (!running || !connected) return;
        const silentFor = Math.round((Date.now() - lastServerMessageAt) / 1000);
        if (silentFor > 45) {
          $set('monitorAiState', 'Connected · no recent AI response');
          $set('aiStatus', `No Gemini server message for ${silentFor}s. Audio capture may still be running; check speaker volume, API quota and network. Do not trade on stale output.`);
          classStatus('monitorAiState', false);
        }
      }, 10000);
      audioTrack.addEventListener('ended', () => { if (running) stopMonitor('Audio capture ended.'); }, {once:true});
      $set('streamState', 'LIVE MONITORING');
      $set('monitorMessage', screenVideoTrack
        ? 'Live monitor active: continuous microphone/tab audio plus screen frames (~1 per second) are being sent to Gemini 3.8 Live. Keep the stream and this page open.'
        : (/Android/i.test(navigator.userAgent)
          ? 'Live microphone audio is streaming. Android Chrome cannot share its screen to this web app; the Excel/chart reader is NOT active on this phone. A native MediaProjection app is required.'
          : 'Live audio monitoring active; no screen frames are available, so Excel/chart reading is disabled.'));
      updateCounters();
    } catch (err) {
      $set('monitorMessage', err.message || 'Could not start monitoring.');
      await stopMonitor('Start failed: ' + (err.message || 'Unknown error'));
    }
  }

  function cleanupMedia() {
    clearInterval(frameTimer); frameTimer = null;
    clearInterval(audioMeterTimer); audioMeterTimer = null;
    try { if (processor) processor.disconnect(); } catch {}
    try { if (sourceNode) sourceNode.disconnect(); } catch {}
    try { if (silentGain) silentGain.disconnect(); } catch {}
    try { if (audioContext) audioContext.close(); } catch {}
    audioContext = null; processor = sourceNode = silentGain = analyser = null;
    [displayStream, microphoneStream].forEach(stream => stream?.getTracks?.().forEach(t => { try { t.stop(); } catch {} }));
    displayStream = microphoneStream = null; audioTrack = screenVideoTrack = null;
    if (mediaVideoElement) { try { mediaVideoElement.pause(); } catch {} mediaVideoElement.srcObject = null; mediaVideoElement = null; }
    if (wakeLock) { try { wakeLock.release(); } catch {} wakeLock = null; }
  }

  async function stopMonitor(message = 'Monitoring stopped.') {
    if (!running && !liveSocket) return;
    running = false; connected = false; connecting = false;
    clearTimeout(reconnectTimer); reconnectTimer = null;
    clearInterval(watchdogTimer); watchdogTimer = null;
    const ws = liveSocket; liveSocket = null;
    if (ws && ws.readyState < WebSocket.CLOSING) { try { ws.close(1000, 'User stopped monitoring'); } catch {} }
    cleanupMedia();
    $('monitorToggle').textContent = 'START MONITORING';
    $('monitorToggle').classList.remove('danger');
    $('monitorToggle').setAttribute('aria-pressed', 'false');
    $set('monitorAudioState', 'Stopped'); $set('monitorScreenState', 'Stopped'); $set('monitorAiState', 'Stopped');
    $set('monitorMessage', message); $set('streamState', 'Monitoring stopped');
    updateCounters();
    try { await loadSheets(); } catch {}
  }

  async function loadSheets() {
    try {
      const res = await fetch('/api/stream/latest-sheet', {cache:'no-store'}).then(r=>r.json());
      if (res.found && res.sheet) renderSheet(res.sheet, false);
      $('sheetCsv').href = '/api/stream/sheets.csv';
    } catch {}
  }

  $('monitorToggle').addEventListener('click', () => running ? stopMonitor() : startMonitor());
  $('executionMode')?.addEventListener('change', setModePill);
  $('brokerSelect')?.addEventListener('change', setModePill);
  $('underlying')?.addEventListener('change', () => { if (running) $set('monitorMessage', 'Underlying changed. New model analysis will focus on ' + $('underlying').value + '.'); });
  $('ytUrl')?.addEventListener('change', () => { try { loadStream(); } catch { $set('streamState', 'Paste an individual live/video Share link'); } });
  document.addEventListener('visibilitychange', () => {
    if (running && document.hidden) $set('monitorMessage', 'App is in the background. Android may pause screen/audio capture. Keep Chrome/QUANT PILOT in the foreground for reliable monitoring.');
  });
  window.addEventListener('pagehide', () => { if (running) stopMonitor('Page was closed. Monitoring stopped.'); });

  healthCheck().then(h => {
    setModePill();
    if (!h.live_ai_configured) $set('monitorMessage', 'One-time setup needed: add GEMINI_API_KEY to backend/.env and restart Termux.');
  }).catch(err => $set('serverState', 'Engine offline · ' + err.message));
  loadSheets();
})();
