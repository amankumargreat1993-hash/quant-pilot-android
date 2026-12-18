/* Confirmed-fill audio alerts: separate Demo and Real signatures. */
(() => {
  'use strict';
  const button = document.getElementById('executionSoundButton');
  const status = document.getElementById('executionSoundStatus');
  if (!button || !status) return;

  const ENABLE_KEY = 'qp.execution.sounds.enabled.v1';
  const CURSOR_KEY = 'qp.execution.sounds.cursor.v1';
  let storedEnabled = null;
  try { storedEnabled = localStorage.getItem(ENABLE_KEY); } catch { /* Audio remains enabled for this page session. */ }
  let enabled = storedEnabled !== '0';
  let audioContext = null;
  let audioUnlocked = false;
  let cursor = null;
  let pollBusy = false;
  let pollTimer = null;

  const setStatus = (message, bad = false) => {
    status.textContent = message;
    status.classList.toggle('badtxt', bad);
  };

  function renderToggle() {
    button.textContent = enabled ? 'Fill sounds: ON' : 'Fill sounds: OFF';
    button.setAttribute('aria-pressed', enabled ? 'true' : 'false');
    setStatus(enabled
      ? (audioUnlocked ? 'Fill sounds enabled · DEMO and REAL use different tones.' : 'Fill sounds enabled · sound starts after your first click/tap in this dashboard.')
      : 'Fill sounds muted. Execution alerts continue to be saved in the journal.');
  }

  function ensureAudioContext() {
    const AudioCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtor) {
      setStatus('This browser does not support Web Audio; execution records will still appear in the journal.', true);
      return null;
    }
    if (!audioContext) audioContext = new AudioCtor();
    return audioContext;
  }

  async function unlockAudio() {
    if (!enabled || audioUnlocked) return;
    const context = ensureAudioContext();
    if (!context) return;
    try {
      if (context.state === 'suspended') await context.resume();
      audioUnlocked = context.state === 'running';
      renderToggle();
      if (audioUnlocked) flushQueuedSounds();
    } catch {
      setStatus('Browser blocked sound playback. Tap the Fill sounds button once to enable audio.', true);
    }
  }

  // A simple synthesized beep avoids external audio files and works offline.
  function tone(frequency, startAt, duration, waveform, peak = 0.14) {
    const ctx = audioContext;
    if (!ctx || !audioUnlocked || !enabled) return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = waveform;
    osc.frequency.setValueAtTime(frequency, startAt);
    gain.gain.setValueAtTime(0.0001, startAt);
    gain.gain.exponentialRampToValueAtTime(peak, startAt + 0.018);
    gain.gain.exponentialRampToValueAtTime(0.0001, startAt + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(startAt);
    osc.stop(startAt + duration + 0.02);
  }

  function playDemoSound() {
    const ctx = audioContext;
    if (!ctx || !audioUnlocked || !enabled) return;
    const t = ctx.currentTime + 0.025;
    // DEMO: bright, short rising two-note chime.
    tone(784, t, 0.13, 'sine', 0.12);
    tone(1174, t + 0.15, 0.2, 'sine', 0.12);
  }

  function playRealSound() {
    const ctx = audioContext;
    if (!ctx || !audioUnlocked || !enabled) return;
    const t = ctx.currentTime + 0.025;
    // REAL: unmistakably different lower, three-note alert with a triangle timbre.
    tone(392, t, 0.17, 'triangle', 0.17);
    tone(494, t + 0.2, 0.17, 'triangle', 0.17);
    tone(659, t + 0.4, 0.27, 'triangle', 0.17);
  }

  const queued = [];
  function playAlert(alert) {
    if (!enabled) return;
    if (!audioUnlocked) {
      queued.push(alert);
      return;
    }
    const mode = String(alert.mode || '').toUpperCase();
    if (mode === 'LIVE') playRealSound();
    else playDemoSound();
    const label = `${mode === 'LIVE' ? 'REAL' : 'DEMO'} ${alert.event_type || 'FILL'} · ${alert.broker || 'BROKER'} · ${alert.symbol || ''} · qty ${alert.quantity ?? '—'} · ${alert.order_id || ''}`;
    setStatus(`Execution confirmed: ${label}`);
  }

  function flushQueuedSounds() {
    if (!enabled || !audioUnlocked || queued.length === 0) return;
    const recent = queued.splice(0, 10);
    recent.forEach((alert, index) => window.setTimeout(() => playAlert(alert), index * 320));
  }

  function getStoredCursor() {
    try {
      const value = localStorage.getItem(CURSOR_KEY);
      if (value === null) return null;
      const number = Number(value);
      return Number.isSafeInteger(number) && number >= 0 ? number : null;
    } catch { return null; }
  }

  function saveCursor(value) {
    cursor = Number(value) || 0;
    try { localStorage.setItem(CURSOR_KEY, String(cursor)); } catch { /* Cursor remains valid for this page session. */ }
  }

  async function pollAlerts() {
    if (pollBusy) return;
    pollBusy = true;
    try {
      if (cursor === null) {
        const saved = getStoredCursor();
        if (saved === null) {
          const initial = await fetch('/api/execution/alerts?bootstrap=true', {cache:'no-store'});
          if (!initial.ok) throw new Error(`HTTP ${initial.status}`);
          const snapshot = await initial.json();
          saveCursor(snapshot.latest_id || 0); // Do not replay alerts from before this browser was first enabled.
          return;
        }
        cursor = saved;
      }
      const response = await fetch(`/api/execution/alerts?after_id=${encodeURIComponent(cursor)}&limit=50`, {cache:'no-store'});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      // A cleared/recreated database can restart its AUTOINCREMENT cursor.
      // Reset the browser cursor instead of silently skipping every new fill.
      if (Number.isSafeInteger(Number(data.latest_id)) && Number(data.latest_id) < cursor) {
        saveCursor(0);
        return;
      }
      for (const alert of (data.alerts || [])) {
        playAlert(alert);
        saveCursor(alert.id);
      }
      if (!data.alerts?.length && Number(data.latest_id) > cursor) saveCursor(data.latest_id);
    } catch (error) {
      setStatus(`Execution sound feed reconnecting: ${error.message}`, true);
    } finally {
      pollBusy = false;
    }
  }

  button.addEventListener('click', async () => {
    enabled = !enabled;
    try { localStorage.setItem(ENABLE_KEY, enabled ? '1' : '0'); } catch { /* Continue for this page session. */ }
    if (enabled) await unlockAudio();
    else queued.length = 0;
    renderToggle();
  });

  // Starting/stopping a livestream is itself a user gesture and normally unlocks audio.
  document.addEventListener('pointerdown', () => { unlockAudio(); }, {capture:true, once:true});
  document.addEventListener('keydown', () => { unlockAudio(); }, {capture:true, once:true});
  renderToggle();
  pollAlerts();
  pollTimer = window.setInterval(pollAlerts, 1200);
  window.addEventListener('pagehide', () => { if (pollTimer) window.clearInterval(pollTimer); });
})();
