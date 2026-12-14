/* Legacy V4 capture module retained for compatibility; V5.4.0 uses live-monitor.js. */
(() => {
  const $ = id => document.getElementById(id);
  const SEGMENT_MS = 15000;
  const MAX_QUEUE = 5;
  let running = false;
  let displayStream = null;
  let micStream = null;
  let composedStream = null;
  let placeholderCanvas = null;
  let recorder = null;
  let segmentTimer = null;
  let wakeLock = null;
  let sessionId = '';
  try { sessionId = window.localStorage.getItem('qp_last_stream_session') || ''; } catch {}
  let segmentNo = 0;
  let uploadQueue = [];
  let uploadBusy = false;
  let transcriptContext = '';
  let currentAudioSource = 'none';
  let aiConfigured = false;
  let lastDecision = 'WAIT';
  let lastScreenTrack = null;
  let lastAudioTrack = null;
  let audioContext = null;
  let audioMeterTimer = null;

  const set = (id, value) => { const el = $(id); if (el) el.textContent = value; };
  const randomId = () => (window.crypto?.randomUUID?.() || (`qp-${Date.now()}-${Math.random().toString(16).slice(2)}`)).replace(/[^A-Za-z0-9_.:-]/g, '').slice(0, 80);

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

  function statusClass(el, good) {
    if (!el) return;
    el.classList.toggle('goodtxt', !!good);
    el.classList.toggle('badtxt', good === false);
  }

  function setMonitorStatus(audio, screen, ai, message) {
    set('monitorAudioState', audio);
    set('monitorScreenState', screen);
    set('monitorAiState', ai);
    set('monitorMessage', message);
    statusClass($('monitorAudioState'), /captured|recording/i.test(audio));
    statusClass($('monitorScreenState'), /captured|sharing/i.test(screen));
    statusClass($('monitorAiState'), /ready|active|processed/i.test(ai));
  }

  async function healthCheck() {
    const r = await fetch('/api/health', {cache: 'no-store'});
    if (!r.ok) throw new Error('Local engine is not responding.');
    const h = await r.json();
    aiConfigured = !!(h.clip_ai_configured ?? h.ai_configured);
    set('serverState', `Engine online · v${h.version || '4'}`);
    set('monitorAiState', aiConfigured ? `Ready · ${h.clip_ai_model || h.ai_model || 'Gemini'}` : 'Gemini key missing');
    set('aiStatus', aiConfigured ? `AI configured · ${h.ai_model || 'Gemini'} · analyzing 15-second audio/video segments.` : 'AI key missing. Add GEMINI_API_KEY in backend/.env, then restart Termux. Capture permissions alone do not provide AI analysis.');
    return h;
  }

  function loadVideo() {
    const raw = $('ytUrl')?.value?.trim() || '';
    const id = parseVideoId(raw);
    if (!id) throw new Error('Paste an individual YouTube video or livestream Share URL first.');
    if ($('loadStream')) $('loadStream').click();
    $('player').src = `https://www.youtube.com/embed/${encodeURIComponent(id)}?playsinline=1&rel=0`;
    $('playerWrap').classList.remove('hidden');
    set('streamState', 'Livestream loaded · press Play in the player');
    return id;
  }

  async function requestScreen() {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      set('monitorScreenState', 'Unavailable in this browser');
      return null;
    }
    // Called directly from the Start button flow so the browser sees a user gesture.
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: {frameRate: {ideal: 1, max: 2}},
        audio: true
      });
      displayStream = stream;
      const vt = stream.getVideoTracks()[0] || null;
      if (vt) {
        lastScreenTrack = vt;
        set('monitorScreenState', 'Sharing · sampled in short clips');
        vt.addEventListener('ended', () => {
          if (running) stopMonitor('Screen sharing ended. Tap Start Monitoring again to resume.');
        }, {once: true});
      }
      const preview = $('screenPreview');
      if (preview) {
        // Keep preview hidden to avoid a recursive screen-within-screen feedback loop.
        preview.srcObject = stream;
        preview.classList.add('hidden');
        preview.muted = true;
        await preview.play().catch(() => {});
      }
      return stream;
    } catch (e) {
      displayStream = null;
      set('monitorScreenState', e?.name === 'NotAllowedError' ? 'Permission not granted' : 'Not available');
      return null;
    }
  }

  async function getAudioTrack() {
    const displayAudio = displayStream?.getAudioTracks?.().find(t => t.readyState === 'live');
    if (displayAudio) {
      currentAudioSource = 'shared screen/tab audio';
      return displayAudio;
    }
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('This browser cannot access the microphone.');
    micStream = await navigator.mediaDevices.getUserMedia({
      audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true}
    });
    const mic = micStream.getAudioTracks()[0];
    if (!mic) throw new Error('Microphone permission was granted but no audio track is available.');
    currentAudioSource = 'phone microphone';
    return mic;
  }

  function makePlaceholderVideoTrack() {
    const canvas = document.createElement('canvas');
    canvas.width = 640; canvas.height = 360;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#101827'; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#d8e5f7'; ctx.font = 'bold 26px sans-serif'; ctx.fillText('Screen capture unavailable', 35, 165);
    ctx.font = '18px sans-serif'; ctx.fillText('Audio-only review segment', 35, 205);
    const stream = canvas.captureStream(1);
    placeholderCanvas = stream;
    return stream.getVideoTracks()[0];
  }

  function chooseMimeType() {
    if (!window.MediaRecorder) return '';
    const options = ['video/webm;codecs=vp8,opus', 'video/webm;codecs=vp9,opus', 'video/webm', 'video/mp4'];
    return options.find(x => MediaRecorder.isTypeSupported(x)) || '';
  }

  function updateCounters() {
    set('captureCounters', `Segments captured: ${segmentNo} · queue: ${uploadQueue.length}${uploadBusy ? ' · AI processing' : ''} · audio source: ${currentAudioSource}`);
  }

  async function startAudioMeter(track) {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      audioContext = new Ctx();
      await audioContext.resume();
      const source = audioContext.createMediaStreamSource(new MediaStream([track]));
      const analyser = audioContext.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      const data = new Uint8Array(analyser.fftSize);
      audioMeterTimer = setInterval(() => {
        if (!running || track.readyState !== 'live') return;
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) { const v = (data[i] - 128) / 128; sum += v * v; }
        const rms = Math.sqrt(sum / data.length);
        set('monitorAudioState', rms > 0.006 ? `Audio signal detected · ${currentAudioSource}` : `Recording · quiet input (${currentAudioSource})`);
        statusClass($('monitorAudioState'), rms > 0.006);
      }, 1200);
    } catch { /* Capture still works when an audio meter is unavailable. */ }
  }

  function beginSegment() {
    if (!running || !composedStream) return;
    const mimeType = chooseMimeType();
    if (!mimeType) {
      setMonitorStatus('Ready', 'Capture active', 'Unsupported recorder', 'This Chrome build cannot encode a WebM/MP4 screen-and-audio clip. Stop monitoring; a native Android app is needed on this device/browser.');
      stopMonitor('Recording format unsupported.');
      return;
    }
    let parts = [];
    const startIso = new Date().toISOString();
    try {
      recorder = new MediaRecorder(composedStream, {mimeType, videoBitsPerSecond: 420000, audioBitsPerSecond: 64000});
      const activeRecorder = recorder;
      activeRecorder.ondataavailable = e => { if (e.data && e.data.size) parts.push(e.data); };
      activeRecorder.onerror = e => set('monitorMessage', `Recorder issue: ${e.error?.message || 'unknown error'}`);
      activeRecorder.onstop = () => {
        const blob = new Blob(parts, {type: mimeType.split(';')[0]});
        parts = [];
        if (blob.size > 1500) enqueueClip(blob, startIso, mimeType.split(';')[0]);
        if (running) {
          setTimeout(beginSegment, 250);
        } else {
          cleanupStreams();
          setMonitorStatus('Stopped', 'Stopped', aiConfigured ? 'Ready' : 'AI key missing', 'Monitoring stopped. The final complete clip has been queued for analysis.');
        }
      };
      activeRecorder.start();
      setMonitorStatus('Recording · ' + currentAudioSource, lastScreenTrack ? 'Sharing screen' : 'No screen · audio only', aiConfigured ? 'Ready · Gemini' : 'Capture only · AI key missing', aiConfigured ? 'Live capture is running. Each short segment is sent for combined speech, chart and spreadsheet review.' : 'Capture is running but AI is not configured. Add GEMINI_API_KEY to enable transcription and visual analysis.');
      segmentTimer = setTimeout(() => {
        if (running && recorder === activeRecorder && activeRecorder.state === 'recording') activeRecorder.stop();
      }, SEGMENT_MS);
    } catch (e) {
      setMonitorStatus('Failed', 'Failed', 'Unavailable', `Could not start recording: ${e.message}`);
      stopMonitor('Recorder could not start.');
    }
  }

  function enqueueClip(blob, startIso, mimeType) {
    if (!aiConfigured) {
      segmentNo++;
      updateCounters();
      set('monitorMessage', 'Captured a segment, but it was not sent: configure Gemini API key to enable analysis.');
      return;
    }
    uploadQueue.push({blob, startIso, mimeType});
    updateCounters();
    if (uploadQueue.length >= MAX_QUEUE) {
      set('monitorMessage', 'AI processing is falling behind. Monitoring is pausing at the queue limit so it does not silently skip more of the stream. Let queued clips finish, then tap Start again.');
      processQueue();
      stopMonitor('Paused to avoid silently dropping captured segments.');
      return;
    }
    processQueue();
  }

  async function processQueue() {
    if (uploadBusy || !uploadQueue.length) return;
    uploadBusy = true;
    while (uploadQueue.length) {
      const item = uploadQueue.shift();
      segmentNo++;
      updateCounters();
      try {
        set('monitorAiState', `Analyzing clip ${segmentNo}…`);
        const response = await fetch(`/api/analyze-clip?underlying=${encodeURIComponent($('underlying').value)}`, {
          method: 'POST',
          headers: {
            'Content-Type': item.mimeType,
            'X-Session-Id': sessionId,
            'X-Clip-Start': item.startIso,
            'X-Transcript-Context': encodeURIComponent(transcriptContext.slice(-7000))
          },
          body: item.blob
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
        if (result.speech_transcript) {
          transcriptContext = (transcriptContext + '\n' + result.speech_transcript).slice(-12000);
          const tx = $('transcript'); if (tx) tx.value = transcriptContext;
        }
        renderDecision(result);
        if (result.sheet_detected) await loadSheets();
        set('monitorAiState', result.ai_enabled ? `Active · clip ${segmentNo} reviewed` : 'AI key missing');
      } catch (e) {
        set('monitorAiState', 'Analysis error');
        set('monitorMessage', `Capture continues, but AI analysis failed: ${e.message}`);
      }
      updateCounters();
    }
    uploadBusy = false;
    updateCounters();
  }

  function renderDecision(r) {
    const decision = ['NO_TRADE', 'WAIT', 'REVIEW_SIGNAL'].includes(r.decision) ? r.decision : 'WAIT';
    lastDecision = decision;
    const badge = $('decisionBadge');
    badge.textContent = decision.replaceAll('_', ' ');
    badge.className = 'pill ' + (decision === 'REVIEW_SIGNAL' ? 'goodtxt' : decision === 'NO_TRADE' ? 'badtxt' : '');
    const panel = $('monitorResult');
    panel.replaceChildren();
    const p = document.createElement('p');
    p.className = `decision-title decision-${decision}`;
    p.textContent = `${decision.replaceAll('_', ' ')} · confidence ${Number(r.confidence || 0)}%`;
    panel.appendChild(p);
    const signal = r.signal || {};
    const fields = [
      ['Underlying', signal.underlying], ['Direction', signal.direction], ['Option', signal.option_type],
      ['Strike', signal.strike], ['Entry', signal.entry], ['Stop-loss', signal.stop_loss], ['Target', signal.target]
    ];
    const grid = document.createElement('div'); grid.className = 'smallgrid';
    fields.forEach(([label, value]) => {
      const cell = document.createElement('div');
      const name = document.createElement('span'); name.textContent = label;
      const val = document.createElement('b'); val.textContent = (value === null || value === undefined || value === '') ? '—' : String(value);
      cell.append(name, val); grid.appendChild(cell);
    });
    panel.appendChild(grid);
    if (r.speech_transcript) {
      const t = document.createElement('p'); t.className = 'hint'; t.textContent = `Heard: ${r.speech_transcript}`; panel.appendChild(t);
    }
    const evidence = Array.isArray(r.evidence) ? r.evidence : [];
    evidence.slice(0, 5).forEach(x => { const li = document.createElement('p'); li.className = 'hint'; li.textContent = '• ' + x; panel.appendChild(li); });
    const missing = Array.isArray(r.missing_fields) ? r.missing_fields : [];
    if (missing.length) { const m = document.createElement('p'); m.className = 'hint warn'; m.textContent = 'Missing: ' + missing.join(', '); panel.appendChild(m); }
    if (r.warning) { const w = document.createElement('p'); w.className = 'hint warn'; w.textContent = r.warning; panel.appendChild(w); }
    set('aiStatus', r.ai_enabled ? `Analyzed by ${r.model || 'Gemini'} · each segment is advisory only.` : (r.warning || 'AI not configured'));
  }

  async function loadSheets() {
    if (!sessionId) return;
    try {
      const r = await fetch(`/api/stream/sheets?session_id=${encodeURIComponent(sessionId)}`, {cache: 'no-store'}).then(x => x.json());
      $('sheetCsv').href = '/api/stream/sheets.csv';
      const list = r.observations || [];
      let newest = list.length ? (list[0].sheet || {}) : null;
      if (!newest) {
        const prior = await fetch('/api/stream/latest-sheet', {cache: 'no-store'}).then(x => x.json());
        if (prior.found) {
          newest = prior.sheet || {};
          set('sheetStatus', `Remembered sheet layout from an earlier day · ${newest.title || 'Untitled sheet'} · ${newest.headers?.length || 0} columns. Waiting to capture today's rows.`);
        } else return;
      } else {
        set('sheetStatus', `Captured ${list.length} spreadsheet view(s) · latest: ${newest.title || 'Untitled sheet'} · ${newest.headers?.length || 0} columns · confidence ${newest.transcription_confidence || 0}%. Saved locally in this Termux database.`);
      }
      const host = $('sheetTable'); host.replaceChildren();
      if (newest.headers?.length) {
        const table = document.createElement('table');
        const thead = document.createElement('thead'); const tr = document.createElement('tr');
        newest.headers.forEach(h => { const th = document.createElement('th'); th.textContent = h; tr.appendChild(th); });
        thead.appendChild(tr); table.appendChild(thead);
        const tbody = document.createElement('tbody');
        (newest.rows || []).slice(0, 25).forEach(row => {
          const rtr = document.createElement('tr');
          const values = Array.isArray(row.values) ? row.values : [];
          for (let i=0; i<newest.headers.length; i++) { const td = document.createElement('td'); td.textContent = values[i] ?? ''; rtr.appendChild(td); }
          tbody.appendChild(rtr);
        });
        table.appendChild(tbody); host.appendChild(table);
      } else {
        const note = document.createElement('p'); note.className = 'hint'; note.textContent = newest.layout_notes || 'A spreadsheet may have been visible, but clear columns/rows could not be recovered.'; host.appendChild(note);
      }
      if (newest.strategy_rules?.length) {
        const h = document.createElement('p'); h.className='hint'; h.textContent='Presenter rules observed: ' + newest.strategy_rules.join(' | '); host.appendChild(h);
      }
    } catch (e) { set('sheetStatus', `Could not load saved spreadsheet observations: ${e.message}`); }
  }

  function cleanupStreams() {
    clearInterval(audioMeterTimer); audioMeterTimer = null;
    if (audioContext) { audioContext.close().catch(() => {}); audioContext = null; }
    [composedStream, displayStream, micStream, placeholderCanvas].forEach(s => s?.getTracks?.().forEach(t => { try {t.stop();} catch {} }));
    composedStream = displayStream = micStream = placeholderCanvas = null;
    lastScreenTrack = lastAudioTrack = null;
    const preview = $('screenPreview'); if (preview) { preview.srcObject = null; preview.classList.add('hidden'); }
    if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
  }

  async function startMonitor() {
    if (running) return;
    let videoId;
    try { videoId = loadVideo(); }
    catch (e) { set('monitorMessage', e.message); return; }
    running = true;
    sessionId = randomId();
    try { window.localStorage.setItem('qp_last_stream_session', sessionId); } catch {}
    segmentNo = 0; uploadQueue = []; transcriptContext = '';
    $('monitorToggle').textContent = 'STOP MONITORING';
    $('monitorToggle').classList.add('danger');
    set('streamState', 'Stream loaded · monitoring initializing');
    setMonitorStatus('Requesting permission…', 'Requesting permission…', 'Checking…', 'Approve screen sharing and audio permission. Keep this page in the foreground and make sure the livestream is playing with audible sound.');
    $('sheetCsv').href = '/api/stream/sheets.csv';
    // Launch getDisplayMedia immediately from the click handler, before any awaited call.
    // Browser security requires a fresh user gesture for the screen-capture permission prompt.
    const screenPromise = requestScreen();
    try { if ('wakeLock' in navigator) wakeLock = await navigator.wakeLock.request('screen'); } catch {}
    try { await healthCheck(); } catch (e) { setMonitorStatus('Off', 'Off', 'Backend offline', e.message); stopMonitor(e.message); return; }
    const screen = await screenPromise;
    if (!running) { cleanupStreams(); return; }
    let audioTrack = null;
    try { audioTrack = await getAudioTrack(); }
    catch (e) {
      if (screen?.getAudioTracks?.().length) audioTrack = screen.getAudioTracks()[0];
      else { setMonitorStatus('No audio', screen ? 'Screen shared' : 'Unavailable', 'Stopped', e.message); stopMonitor(e.message); return; }
    }
    if (!audioTrack || audioTrack.readyState !== 'live') {
      setMonitorStatus('No live audio track', screen ? 'Screen shared' : 'Unavailable', 'Stopped', 'The browser did not provide internal audio or microphone input. Check Android microphone permission.');
      stopMonitor('No audio track available.'); return;
    }
    lastAudioTrack = audioTrack;
    let videoTrack = screen?.getVideoTracks?.()[0] || null;
    if (!videoTrack) videoTrack = makePlaceholderVideoTrack();
    composedStream = new MediaStream([videoTrack, audioTrack]);
    audioTrack.addEventListener('ended', () => { if (running) stopMonitor('Audio input ended.'); }, {once: true});
    audioTrack.addEventListener('mute', () => set('monitorAudioState', 'Muted · check volume'), {once: false});
    audioTrack.addEventListener('unmute', () => set('monitorAudioState', `Recording · ${currentAudioSource}`), {once: false});
    set('monitorAudioState', `Recording · ${currentAudioSource}`);
    startAudioMeter(audioTrack);
    set('monitorScreenState', screen ? 'Screen sharing active' : 'Unavailable · audio only');
    set('monitorMessage', screen ? 'Audio and screen capture are running. Clips are analyzed in sequence; allow Gemini time to process each one.' : 'Audio is running, but screen capture was not available. Excel/chart reading is OFF for this session.');
    beginSegment();
  }

  function stopMonitor(message = 'Monitoring stopped by user.') {
    if (!running && !recorder) return;
    running = false;
    clearTimeout(segmentTimer); segmentTimer = null;
    $('monitorToggle').textContent = 'START MONITORING';
    $('monitorToggle').classList.remove('danger');
    set('monitorMessage', message);
    if (recorder && recorder.state === 'recording') {
      try { recorder.stop(); } catch { cleanupStreams(); }
    } else {
      cleanupStreams();
      setMonitorStatus('Stopped', 'Stopped', aiConfigured ? 'Ready' : 'AI key missing', message);
    }
  }

  $('monitorToggle').addEventListener('click', () => running ? stopMonitor() : startMonitor());
  $('ytUrl').addEventListener('change', () => {
    try { loadVideo(); } catch (e) { set('streamState', 'Paste video Share URL'); }
  });
  document.addEventListener('visibilitychange', () => {
    if (running && document.hidden) set('monitorMessage', 'QUANT PILOT is in the background. Android may pause the browser capture; keep this page visible for the most reliable session.');
  });
  window.addEventListener('beforeunload', () => { if (running) stopMonitor('Page closed.'); });

  // Surface current session status and restore the simple, single-control default view.
  healthCheck().then(async h => {
    if (!(h.clip_ai_configured ?? h.ai_configured)) setMonitorStatus('Off', 'Off', 'Gemini key missing', 'Gemini is not configured yet. Add GEMINI_API_KEY to backend/.env and restart the backend before starting analysis.');
    else setMonitorStatus('Off', 'Off', 'Ready', 'Ready. Paste a stream link and tap Start Monitoring.');
    try {
      if (sessionId) {
        $('sheetCsv').href = '/api/stream/sheets.csv';
        await loadSheets();
      }
      const prior = await fetch('/api/stream/latest-sheet', {cache: 'no-store'}).then(x => x.json());
      if (prior.found && prior.sheet && !$('sheetTable').children.length) {
        const sh = prior.sheet;
        set('sheetStatus', `Remembered sheet layout from earlier session · ${sh.title || 'Untitled sheet'} · ${(sh.headers || []).length} columns. Today's rows will be added when detected.`);
        const host = $('sheetTable'); host.replaceChildren();
        if (sh.headers?.length) {
          const table = document.createElement('table'); const thead = document.createElement('thead'); const tr = document.createElement('tr');
          sh.headers.forEach(h => { const th = document.createElement('th'); th.textContent = h; tr.appendChild(th); });
          thead.appendChild(tr); table.appendChild(thead); host.appendChild(table);
        }
      }
    } catch {}
  }).catch(() => setMonitorStatus('Off', 'Off', 'Backend offline', 'Start the Termux backend first.'));
})();
