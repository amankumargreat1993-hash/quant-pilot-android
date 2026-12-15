/* QUANT PILOT: render results saved by the Termux direct-stream process. */
(() => {
  const $ = id => document.getElementById(id);
  if (!$('monitorResult') || !$('decisionBadge')) return;
  let lastId = '';
  let busy = false;

  const node = (tag, className, text) => {
    const el = document.createElement(tag);
    if (className) el.className = className;
    el.textContent = text == null ? '' : String(text);
    return el;
  };

  function render(review) {
    const decision = ['NO_TRADE', 'WAIT', 'REVIEW_SIGNAL'].includes(review.decision) ? review.decision : 'WAIT';
    const signal = review.signal || {};
    const execution = review.execution || {};
    $('decisionBadge').textContent = decision.replaceAll('_', ' ');
    $('decisionBadge').className = 'pill ' + (decision === 'REVIEW_SIGNAL' ? 'goodtxt' : decision === 'NO_TRADE' ? 'badtxt' : '');

    const panel = $('monitorResult');
    panel.replaceChildren();
    panel.appendChild(node('p', `decision-title decision-${decision}`, `${decision.replaceAll('_', ' ')} · reading confidence ${Number(review.confidence || 0)}%`));
    const grid = node('div', 'smallgrid', '');
    [['Underlying', signal.underlying], ['Direction', signal.direction], ['Option', signal.option_type],
      ['Strike', signal.strike], ['Entry', signal.entry], ['Stop-loss', signal.stop_loss],
      ['Target', signal.target]].forEach(([label, value]) => {
      const cell = node('div', '', '');
      cell.appendChild(node('span', '', label));
      cell.appendChild(node('b', '', value == null || value === '' ? '—' : value));
      grid.appendChild(cell);
    });
    panel.appendChild(grid);
    if (review.speech_transcript) panel.appendChild(node('p', 'hint', review.speech_transcript.slice(-1200)));
    const placed = Array.isArray(execution.placed) ? execution.placed : [];
    const executionText = placed.length
      ? `DEMO PAPER POSITION OPENED · ${placed.map(x => `${x.symbol || 'contract'} · ${x.quantity || '—'} units · entry ₹${x.entry || x.limit_price || '—'}`).join(' | ')}`
      : `Execution: ${execution.skipped || (execution.errors?.length ? execution.errors.map(x => Object.values(x).join(': ')).join(' · ') : 'No order opened.')}`;
    panel.appendChild(node('p', placed.length ? 'hint goodtxt' : 'hint warn', executionText));
    for (const item of (review.evidence || []).slice(0, 5)) panel.appendChild(node('p', 'hint', `• ${item}`));
    for (const item of (review.missing_fields || []).slice(0, 8)) panel.appendChild(node('p', 'hint warn', `Missing: ${item}`));

    if (review.speech_transcript && $('liveTranscript')) $('liveTranscript').textContent = review.speech_transcript;
    if (review.sheet?.detected && $('sheetTable')) {
      const host = $('sheetTable'); host.replaceChildren();
      const table = document.createElement('table');
      const thead = document.createElement('thead'); const trh = document.createElement('tr');
      (review.sheet.headers || []).forEach(h => trh.appendChild(node('th', '', h)));
      thead.appendChild(trh); table.appendChild(thead);
      const tbody = document.createElement('tbody');
      (review.sheet.rows || []).slice(0, 40).forEach(row => {
        const tr = document.createElement('tr'); const values = Array.isArray(row.values) ? row.values : [];
        (review.sheet.headers || []).forEach((_, i) => tr.appendChild(node('td', '', values[i] ?? '')));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody); host.appendChild(table);
      if ($('sheetStatus')) $('sheetStatus').textContent = `Direct-stream spreadsheet snapshot · ${review.sheet.title || 'Untitled'} · verify transcribed values.`;
    }
    if ($('aiStatus')) $('aiStatus').textContent = `${review.model || 'Gemini'} · direct Termux stream · ${placed.length ? 'paper execution recorded' : 'review saved'}. REAL execution remains locked in this build.`;
  }

  async function refresh() {
    if (busy) return;
    busy = true;
    try {
      const response = await fetch('/api/stream/latest-review', {cache: 'no-store'});
      if (!response.ok) return;
      const payload = await response.json();
      if (!payload.found || !payload.review || payload.review.id === lastId) return;
      lastId = payload.review.id;
      render(payload.review);
    } catch {
      // The dashboard remains usable if the event poll misses one cycle.
    } finally {
      busy = false;
    }
  }
  refresh();
  window.setInterval(refresh, 1800);
})();
