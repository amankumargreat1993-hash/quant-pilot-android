/* QUANT PILOT automatic execution selector and consolidated broker journal. */
(() => {
  const $ = id => document.getElementById(id);
  const api = async (path, options = {}) => {
    const response = await fetch(path, {cache:'no-store', headers:{'Content-Type':'application/json', ...(options.headers||{})}, ...options});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || data.message || `HTTP ${response.status}`);
    return data;
  };
  const el = (tag, cls, text) => { const n=document.createElement(tag); if(cls)n.className=cls; if(text!==undefined)n.textContent=String(text); return n; };
  const safe = value => value===null || value===undefined || value==='' ? '—' : String(value);
  const fmt = value => { const n=Number(value); return Number.isFinite(n) ? n.toLocaleString('en-IN',{maximumFractionDigits:2}) : '—'; };
  const money = value => { const n=Number(value); return Number.isFinite(n) ? `₹${fmt(n)}` : '—'; };
  let refreshBusy=false;

  async function loadSettings() {
    const s=await api('/api/execution/settings');
    $('autoExecutionMode').value=s.mode || 'DEMO';
    $('autoExecutionBroker').value=s.broker || 'ZERODHA';
    $('executionMode').value=s.mode || 'DEMO';
    $('brokerSelect').value=s.broker || 'ZERODHA';
    $('autoExecutionState').textContent=`${s.mode || 'DEMO'} · automatic`;
    $('autoExecutionNote').textContent=s.mode==='LIVE'
      ? 'REAL mode selected. Entries and lifecycle instructions route automatically; a fresh broker connection, matching account, accepted order receipts and protective-stop reconciliation are required.'
      : 'DEMO mode selected. NSE positions use the paper ledger with automatic trailing/partial/target exits; MT5 orders route to a verified IC Markets Demo terminal.';
    return s;
  }
  async function saveSettings() {
    const mode=$('autoExecutionMode').value;
    const broker=$('autoExecutionBroker').value;
    $('executionMode').value=mode;
    $('brokerSelect').value=broker;
    const s=await api('/api/execution/settings',{method:'POST',body:JSON.stringify({mode,broker})});
    $('executionMode').dispatchEvent(new Event('change'));
    $('brokerSelect').dispatchEvent(new Event('change'));
    await loadSettings();
    await refreshJournal();
    return s;
  }

  function extractChannel(reason) {
    const m=String(reason||'').match(/CHANNEL:([^·]+)(?:·|$)/i);
    return m ? m[1].trim() : (String(reason||'').includes('Dashboard manual') ? 'Dashboard' : '—');
  }
  function appendTable(rows) {
    const host=$('autoTradeJournal'); host.replaceChildren();
    if(!rows.length){host.appendChild(el('div','hint','No automatic trade records yet. Start a detected livestream; validated video/audio instructions and broker receipts will be recorded here.'));return;}
    const table=el('table','journal-table');
    const head=el('thead');const hr=el('tr');
    ['State','Mode / broker','Livestream channel','Market / symbol','Qty / volume','Entry → LTP','SL / target','P&L','Order / ticket','Updated'].forEach(x=>hr.appendChild(el('th','',x)));
    head.appendChild(hr);table.appendChild(head);
    const body=el('tbody');
    rows.sort((a,b)=>String(b.updated||'').localeCompare(String(a.updated||'')));
    for(const r of rows){
      const tr=el('tr');
      const state=el('td');state.appendChild(el('b','',r.status));if(r.error)state.appendChild(el('div','badtxt',r.error));tr.appendChild(state);
      tr.appendChild(el('td','',`${r.mode} · ${r.broker}`));
      tr.appendChild(el('td','',r.channel));
      tr.appendChild(el('td','',`${r.market} · ${r.symbol}`));
      tr.appendChild(el('td','',safe(r.quantity)));
      tr.appendChild(el('td','',`${money(r.entry)} → ${money(r.ltp)}`));
      tr.appendChild(el('td','',`${money(r.sl)} / ${money(r.target)}`));
      tr.appendChild(el('td',Number(r.pnl)<0?'badtxt':'goodtxt',money(r.pnl)));
      tr.appendChild(el('td','',r.order));
      tr.appendChild(el('td','',r.updated ? new Date(r.updated).toLocaleString() : '—'));
      body.appendChild(tr);
    }
    table.appendChild(body);host.appendChild(table);
  }

  async function refreshJournal() {
    if(refreshBusy)return;refreshBusy=true;
    try{
      const [auto,paper,mt5,bridge]=await Promise.all([
        api('/api/auto/positions'),api('/api/paper/account'),api('/api/mt5/signals'),api('/api/mt5/status')
      ]);
      const rows=[];
      const unresolved=new Set(['ENTRY_PENDING','ENTRY_UNKNOWN','CRITICAL_RECOVERY','READY','CLAIMED','PLACED','PENDING_APPROVAL']);
      for(const p of (paper.trades||[])){
        const reason=String(p.reason||'');
        rows.push({source:'PAPER',status:p.status,mode:'DEMO',broker:p.broker||'PAPER',channel:extractChannel(reason),market:p.underlying||'NSE',symbol:p.symbol,
          quantity:p.quantity,entry:p.entry,ltp:p.current_ltp,sl:p.stop_loss,target:p.target,
          pnl:p.status==='CLOSED'?p.pnl:((Number(p.current_ltp||p.entry)-Number(p.entry))*Number(p.quantity)-Number(p.costs||0)+Number(p.realised_pnl||0)),
          order:p.id,updated:p.closed_at||p.opened_at,error:''});
      }
      for(const p of (auto.positions||[])){
        const pnl=Number(p.realised_pnl||0)+(Number(p.current_ltp||p.entry_price||0)-Number(p.entry_price||0))*Number(p.quantity||0);
        rows.push({source:'BROKER',status:p.status,mode:p.mode,broker:p.broker,channel:p.channel_name||p.session_id||'—',market:p.underlying||'NSE',symbol:p.symbol,
          quantity:p.quantity,entry:p.entry_price,ltp:p.current_ltp,sl:p.stop_loss,target:p.target,pnl,order:`Entry ${p.entry_order_id||'—'} · SL ${p.stop_order_id||'—'}`,
          updated:p.updated_at||p.opened_at,error:p.error||''});
      }
      for(const p of (mt5.positions||[])){
        const raw=(()=>{try{return typeof p.result_json==='string'?JSON.parse(p.result_json):p.result||{};}catch{return {};}})();
        rows.push({source:'MT5',status:p.status,mode:p.mode,broker:'IC MARKETS MT5',channel:p.channel_name||p.source_session_id||'—',market:'MT5',symbol:p.symbol,
          quantity:p.volume,entry:p.entry_price,ltp:p.current_price||raw.current_price,sl:p.stop_loss,target:p.target,pnl:p.floating_pnl,
          order:`Ticket ${p.ticket}`,updated:p.updated_at,error:''});
      }
      for(const q of (mt5.signals||[])){
        if(['EXECUTED','FAILED','SKIPPED','REJECTED','EXPIRED'].includes(String(q.status).toUpperCase()))continue;
        rows.push({source:'MT5_QUEUE',status:q.status,mode:q.mode,broker:'IC MARKETS MT5',channel:q.channel_name||q.source_session_id||'—',market:'MT5',symbol:q.symbol,
          quantity:'—',entry:q.entry,ltp:'—',sl:q.stop_loss,target:q.target,pnl:0,order:`Signal ${q.id}`,updated:q.updated_at||q.created_at,error:''});
      }
      $('autoTradeCount').textContent=`${rows.length} records`;
      $('autoOpenCount').textContent=rows.filter(r=>r.status==='OPEN').length;
      $('autoClosedCount').textContent=rows.filter(r=>['CLOSED','EXECUTED'].includes(String(r.status).toUpperCase())).length;
      $('autoRecoveryCount').textContent=rows.filter(r=>unresolved.has(String(r.status).toUpperCase()) || String(r.status).includes('RECOVERY')).length;
      $('mt5BridgeState').textContent=bridge.bridge_connected?`IC Markets MT5 online · ${bridge.account_mode}`:'MT5 terminal offline';
      $('mt5BridgeState').classList.toggle('green',!!bridge.bridge_connected);
      $('mt5BridgeNote').textContent=bridge.bridge_connected
        ? `Terminal ${bridge.terminal_login||'—'} · ${bridge.terminal_server} · ${bridge.account_mode} account · ${bridge.symbol||'—'}. Automatic entries, trailing, partial exits and presenter commands are polled by the EA.`
        : 'Attach ICMarkets_QuantPilot_Bridge to each exact IC Markets Market Watch symbol chart that should execute trades. The EA must report the matching DEMO/REAL account mode.';
      const signalHost=$('mt5SignalQueue');signalHost.replaceChildren();
      const recent=(mt5.signals||[]).slice(0,8);
      if(!recent.length)signalHost.appendChild(el('div','hint','No MT5 trade instructions have been sent to the terminal yet.'));
      recent.forEach(q=>{const item=el('div','mt5-queue-item');item.appendChild(el('b','',`${q.symbol} ${q.direction} · ${q.status} · ${q.mode}`));item.appendChild(el('div','hint',`${q.channel_name||'Channel'} · Entry ${q.entry} · SL ${q.stop_loss} · TP ${q.target} · ${q.created_at||''}`));if(q.result)item.appendChild(el('div','hint',`Terminal: ${q.result.message||q.result.status||''} · ticket ${q.result.ticket||'—'}`));signalHost.appendChild(item);});
      appendTable(rows);
    }catch(error){$('autoTradeJournal').replaceChildren(el('div','hint badtxt',`Journal refresh failed: ${error.message}`));}
    finally{refreshBusy=false;}
  }

  $('autoExecutionMode').addEventListener('change',()=>saveSettings().catch(e=>{$('autoExecutionNote').textContent=e.message;}));
  $('autoExecutionBroker').addEventListener('change',()=>saveSettings().catch(e=>{$('autoExecutionNote').textContent=e.message;}));
  $('autoKillSwitch').addEventListener('click',async()=>{try{await api('/api/live/kill',{method:'POST',body:'{}'});$('autoExecutionState').textContent='NEW ENTRIES PAUSED';}catch(e){$('autoExecutionNote').textContent=e.message;}});
  $('autoResumeSwitch').addEventListener('click',async()=>{try{await api('/api/live/resume',{method:'POST',body:'{}'});$('autoExecutionState').textContent='AUTOMATIC';}catch(e){$('autoExecutionNote').textContent=e.message;}});
  loadSettings().then(refreshJournal).catch(e=>{$('autoExecutionState').textContent='Unavailable';$('autoExecutionNote').textContent=e.message;});
  window.setInterval(refreshJournal,5000);
})();
