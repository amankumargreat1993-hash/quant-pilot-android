/* QUANT PILOT V5.4.0 · actual native screen frame preview (no placeholders presented as captures). */
(() => {
  const $ = id => document.getElementById(id);
  const image = $('latestCapturedFrame');
  const placeholder = $('latestFramePlaceholder');
  const badge = $('frameCaptureBadge');
  const meta = $('latestFrameMeta');
  const screenStatus = $('monitorScreenState');
  if (!image || !placeholder || !badge || !meta) return;
  let sequence = 0;
  let checking = false;
  let lastReceivedAt = null;
  const setBadge = (text, good) => {
    badge.textContent = text;
    badge.classList.toggle('goodtxt', !!good);
    badge.classList.toggle('badtxt', good === false);
  };
  const ageLabel = seconds => seconds < 2 ? 'just now' : `${Math.floor(seconds)}s ago`;
  async function refresh() {
    if (checking) return;
    checking = true;
    try {
      const response = await fetch('/api/capture/status', {cache: 'no-store'});
      if (!response.ok) throw new Error(`Frame endpoint returned HTTP ${response.status}`);
      const info = await response.json();
      if (!info.frame_found) {
        image.classList.add('hidden');
        placeholder.classList.remove('hidden');
        if (info.companion_online) {
          const localFrames = Number(info.companion?.captured_frames || 0);
          const acceptedFrames = Number(info.companion?.uploaded_frames || 0);
          setBadge(localFrames > acceptedFrames ? 'CAPTURED ON PHONE · UPLOAD ISSUE' : 'COMPANION CONNECTED · NO FRAME', false);
          if (localFrames > acceptedFrames) {
            placeholder.innerHTML = `The phone reports ${localFrames} locally captured frame(s), but the dashboard has not accepted one yet.<br><span>Check that Termux V5.4.0 is running at 127.0.0.1:8000 and that the companion upload is not returning an HTTP error.</span>`;
          } else if (localFrames === 0) {
            placeholder.innerHTML = 'Companion is connected, but Android has not produced a frame yet.<br><span>Check screen-sharing approval. Choose Entire screen, then keep YouTube visible.</span>';
          } else {
            placeholder.innerHTML = 'Companion connected. Waiting for the first frame in this backend session.<br><span>It may have restarted since the previous preview. Keep screen sharing active.</span>';
          }
          if (screenStatus) screenStatus.textContent = `Companion online · local frames ${localFrames} · uploaded ${acceptedFrames}`;
          meta.textContent = `Companion status: ${info.companion_status || 'Running'} · screen ${info.companion?.screen_width || '—'}×${info.companion?.screen_height || '—'} · local ${localFrames} / uploaded ${acceptedFrames}.`;
        } else if (info.state === 'COMPANION_OFFLINE') {
          setBadge('COMPANION OFFLINE', false);
          placeholder.textContent = 'The companion heartbeat has stopped. Reopen QUANT PILOT Capture and restart monitoring.';
          if (screenStatus) screenStatus.textContent = 'Capture companion offline';
          meta.textContent = `Last companion contact ${ageLabel(Number(info.companion_age_seconds || 0))}.`;
        } else {
          setBadge('NO COMPANION CONNECTION', false);
          placeholder.innerHTML = 'No frame received yet.<br><span>1. Start the Termux backend. 2. Open QUANT PILOT Capture. 3. Tap START MONITORING. 4. Approve Android screen sharing.</span>';
          if (screenStatus) screenStatus.textContent = 'No native companion connection';
          meta.textContent = 'The backend has not received a heartbeat from the native Android app. The dashboard cannot start Android capture by itself.';
        }
        return;
      }
      lastReceivedAt = info.frame_received_at || null;
      if (Number(info.frame_sequence) !== sequence) {
        const nextSequence = Number(info.frame_sequence) || 0;
        image.onload = () => {
          image.classList.remove('hidden');
          placeholder.classList.add('hidden');
        };
        image.onerror = () => {
          image.classList.add('hidden');
          placeholder.classList.remove('hidden');
          placeholder.textContent = 'A frame was reported, but the JPEG could not be displayed. Check the native capture upload.';
        };
        image.src = `/api/capture/latest-frame.jpg?seq=${encodeURIComponent(nextSequence)}`;
        sequence = nextSequence;
      }
      const age = Number(info.frame_age_seconds ?? 0);
      const fresh = age <= 3.5;
      setBadge(fresh ? 'CAPTURE LIVE' : 'FRAME STALE', fresh);
      if (screenStatus) { screenStatus.textContent = fresh ? `Native capture live · #${sequence}` : `Native frame stale · ${ageLabel(age)}`; screenStatus.classList.toggle('goodtxt', fresh); screenStatus.classList.toggle('badtxt', !fresh); }
      const kb = Math.max(1, Math.round(Number(info.frame_bytes || 0) / 1024));
      const time = lastReceivedAt ? new Date(lastReceivedAt).toLocaleTimeString() : 'time unavailable';
      meta.textContent = `Actual MediaProjection frame · #${sequence} · received ${time} · ${kb} KB · ${ageLabel(age)}. Companion: ${info.companion_status || 'Running'}.`;
    } catch (error) {
      setBadge('BACKEND UNAVAILABLE', false);
      if (screenStatus) { screenStatus.textContent = 'Frame preview unavailable'; screenStatus.classList.remove('goodtxt'); screenStatus.classList.add('badtxt'); }
      meta.textContent = `${error.message}. Check the V5.4.0 backend is running and reload this dashboard.`;
    } finally {
      checking = false;
    }
  }
  refresh();
  window.setInterval(refresh, 1000);
})();
