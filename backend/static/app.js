const $ = id => document.getElementById(id);
let contracts=[], selected=null, recognition=null, parsedSignal=null, lastAccount=null, latestLtp=null, latestLtpAt=0, brokerStates={};
let listenerWanted=false, restartTimer=null, restartDelay=900, wakeLock=null, maxRiskPerTrade=1000, maxOpenPositions=3;
let screenStream=null, screenTimer=null, screenFrameData=null, screenFrameCount=0, lastScreenText="", ocrBusy=false, aiBusy=false, aiConfigured=false, aiDebounce=null, lastAiAt=0;
const money = n => '₹' + Number(n||0).toLocaleString('en-IN',{maximumFractionDigits:2});
const currentBroker = () => $('brokerSelect').value;
const executionMode = () => $('executionMode').value;
async function saveExecutionSettings(){
  try{const r=await api('/api/execution/settings',{method:'POST',body:JSON.stringify({mode:executionMode(),broker:currentBroker()})});return r;}
  catch(e){setText('modeHelp','Could not save execution mode: '+e.message);return null;}
}
async function syncExecutionSettings(){
  try{const r=await api('/api/execution/settings');if(r.mode)$('executionMode').value=r.mode;if(r.broker)$('brokerSelect').value=r.broker;}catch{}
}
async function api(path, opts={}) {
  const r=await fetch(path,{headers:{'Content-Type':'application/json',...(opts.headers||{})},...opts});
  const j=await r.json().catch(()=>({detail:r.statusText}));
  if(!r.ok) throw new Error(j.detail||j.message||'Request failed');
  return j;
}
function setText(id,txt){$(id).textContent=txt;}
function extractVideoId(raw){
  try {
    const u=new URL(raw.trim());
    const host=u.hostname.toLowerCase().replace(/^www\./,'').replace(/^m\./,'');
    if(!['youtube.com','youtube-nocookie.com','youtu.be'].includes(host)) return null;
    if(host==='youtu.be') return u.pathname.split('/').filter(Boolean)[0]||null;
    const v=u.searchParams.get('v'); if(v) return v;
    const m=u.pathname.match(/^\/(?:live|embed|shorts|v)\/([A-Za-z0-9_-]{6,})/);
    return m?m[1]:null;
  } catch { return null; }
}
$('loadStream').onclick=()=>{
  const url=$('ytUrl').value.trim(),id=extractVideoId(url);
  if(!id){setText('streamState','Paste a video / live URL');return;}
  $('player').src=`https://www.youtube.com/embed/${encodeURIComponent(id)}?playsinline=1&rel=0`;
  $('playerWrap').classList.remove('hidden');setText('streamState','Stream loaded · press play');
  $('openYoutube').dataset.url=url;
};
$('openYoutube').onclick=()=>{const u=$('ytUrl').value.trim();if(u&&extractVideoId(u))window.open(u,'_blank','noopener');else alert('Paste a specific YouTube video or livestream URL first.');};

function appendTextArea(id, text, maxChars=10000){
  if(!text)return;const el=$(id);const old=el.value.trim();
  if(old.slice(-text.length)===text)return;
  el.value=(old?old+'\n':'')+text; if(el.value.length>maxChars)el.value=el.value.slice(-maxChars);
  el.scrollTop=el.scrollHeight;
}
function queueAiAnalysis(){
  if(!aiConfigured)return;
  clearTimeout(aiDebounce);const wait=Math.max(4500,18000-(Date.now()-lastAiAt));aiDebounce=setTimeout(()=>runStreamAnalysis(false),wait);
}
async function startRecognition(){
  if(!listenerWanted)return;
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){setText('listenState','Speech recognition unavailable');listenerWanted=false;$('startListen').disabled=false;$('stopListen').disabled=true;return;}
  try{
    const r=new SR();recognition=r;r.lang='en-IN';r.continuous=true;r.interimResults=true;r.maxAlternatives=1;
    r.onstart=()=>{restartDelay=900;setText('listenState','Listening · auto-reconnect ON');};
    r.onresult=e=>{
      let final='';for(let i=e.resultIndex;i<e.results.length;i++){const txt=e.results[i][0]?.transcript||'';if(e.results[i].isFinal)final+=txt+' ';}
      if(final.trim()){appendTextArea('transcript',final.trim());queueAiAnalysis();}
    };
    r.onerror=e=>{
      setText('listenState','Audio service: '+e.error+(listenerWanted?' · retrying':''));
      if(['not-allowed','service-not-allowed','audio-capture'].includes(e.error)){
        listenerWanted=false;clearTimeout(restartTimer);$('startListen').disabled=false;$('stopListen').disabled=true;
        setText('listenState',e.error==='not-allowed'?'Microphone permission blocked':'Microphone unavailable');
      }
    };
    r.onend=()=>{
      if(listenerWanted){setText('listenState','Speech service paused · reconnecting…');
        clearTimeout(restartTimer);restartTimer=setTimeout(()=>{startRecognition();},restartDelay);restartDelay=Math.min(8000,Math.round(restartDelay*1.5));
      }else{setText('listenState','Audio stopped');$('startListen').disabled=false;$('stopListen').disabled=true;}
    };
    r.start();
  }catch(err){
    setText('listenState','Could not start · retrying');clearTimeout(restartTimer);
    if(listenerWanted){restartTimer=setTimeout(startRecognition,Math.min(8000,restartDelay));restartDelay=Math.min(8000,restartDelay*1.5);}
  }
}
$('startListen').onclick=async()=>{
  if(listenerWanted)return;listenerWanted=true;restartDelay=900;
  $('startListen').disabled=true;$('stopListen').disabled=false;
  try{if('wakeLock' in navigator)wakeLock=await navigator.wakeLock.request('screen');}catch{}
  await startRecognition();
};
$('stopListen').onclick=()=>{
  listenerWanted=false;clearTimeout(restartTimer);if(recognition){try{recognition.onend=null;recognition.stop();}catch{}}
  recognition=null;if(wakeLock){try{wakeLock.release();}catch{}wakeLock=null;}
  setText('listenState','Audio stopped');$('startListen').disabled=false;$('stopListen').disabled=true;
};

async function readScreenFrame(){
  if(!screenStream||ocrBusy)return;const video=$('screenPreview');if(!video.videoWidth||!video.videoHeight)return;
  ocrBusy=true;
  try{
    const scale=Math.min(1,1280/video.videoWidth),canvas=document.createElement('canvas');
    canvas.width=Math.max(1,Math.round(video.videoWidth*scale));canvas.height=Math.max(1,Math.round(video.videoHeight*scale));
    const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(video,0,0,canvas.width,canvas.height);
    screenFrameData=canvas.toDataURL('image/jpeg',0.72);screenFrameCount++;
    if(window.Tesseract){
      const result=await Tesseract.recognize(canvas,'eng');const txt=(result.data.text||'').trim();
      if(txt&&txt!==lastScreenText){
        lastScreenText=txt;appendTextArea('screenOcr',`[${new Date().toLocaleTimeString()}] ${txt}`,8000);queueAiAnalysis();
      }
      setText('ocrState',`Screen sampled ${screenFrameCount} times · last OCR ${new Date().toLocaleTimeString()}`);
    }else{setText('ocrState',`Screen sampled ${screenFrameCount} times · OCR library unavailable`);}
    if(aiConfigured && Date.now()-lastAiAt>18000)queueAiAnalysis();
  }catch(err){setText('ocrState','Screen read error: '+err.message);}
  finally{ocrBusy=false;}
}
async function startScreenShare(){
  if(!navigator.mediaDevices?.getDisplayMedia){
    setText('screenState','Screen sharing unavailable in this browser. Use screenshot upload or a native APK.');return;
  }
  try{
    screenStream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{ideal:1,max:2}},audio:false});
    const v=$('screenPreview');v.srcObject=screenStream;v.classList.remove('hidden');await v.play();
    const track=screenStream.getVideoTracks()[0];track.addEventListener('ended',stopScreenShare,{once:true});
    setText('screenState','Screen shared · OCR sampling about every 4 seconds');$('startScreen').disabled=true;$('stopScreen').disabled=false;
    await readScreenFrame();screenTimer=setInterval(readScreenFrame,4000);
  }catch(err){screenStream=null;setText('screenState','Screen share not started: '+(err.message||'permission cancelled'));}
}
function stopScreenShare(){
  clearInterval(screenTimer);screenTimer=null;
  const oldStream=screenStream;screenStream=null;
  if(oldStream){oldStream.getTracks().forEach(t=>{try{t.stop();}catch{}});}
  const v=$('screenPreview');v.srcObject=null;v.classList.add('hidden');
  setText('screenState','Screen sharing stopped');$('startScreen').disabled=false;$('stopScreen').disabled=true;
}
$('startScreen').onclick=startScreenShare;$('stopScreen').onclick=stopScreenShare;
$('screenshot').onchange=async e=>{
  const f=e.target.files?.[0];if(!f)return;
  if(!window.Tesseract){setText('ocrState','OCR library did not load. Paste screen text instead.');return;}
  setText('ocrState','Reading screenshot…');
  try{const result=await Tesseract.recognize(f,'eng');const txt=(result.data.text||'').trim();appendTextArea('screenOcr',`[Uploaded screenshot] ${txt}`,8000);setText('ocrState','Screenshot OCR complete · review extracted text.');
    const reader=new FileReader();reader.onload=()=>{screenFrameData=String(reader.result||'');queueAiAnalysis();};reader.readAsDataURL(f);
  }catch(err){setText('ocrState','OCR failed: '+err.message);}
};
$('analyzeNow').onclick=()=>runStreamAnalysis(true);
async function runStreamAnalysis(manual){
  if(aiBusy)return;const transcript=$('transcript').value.trim(),screen_text=$('screenOcr').value.trim();
  if(!transcript&&!screen_text){if(manual)alert('Start the listener, share the screen, upload a screenshot or paste transcript text first.');return;}
  aiBusy=true;setText('aiStatus','Analysing transcript + screen evidence…');
  try{
    const quoteAge=latestLtpAt?Math.max(0,(Date.now()-latestLtpAt)/1000):null;
    const result=await api('/api/analyze-stream',{method:'POST',body:JSON.stringify({transcript:transcript.slice(-10000),screen_text:screen_text.slice(-6000),screenshot_data_url:screenFrameData||null,underlying:$('underlying').value,latest_option_price:latestLtp||null,quote_age_seconds:quoteAge,selected_symbol:selected?.symbol||null,selected_strike:selected?.strike||null,selected_option_type:selected?.type||null,selected_lot_size:selected?.lot_size||null,quantity:selected?Number($('lots').value||1)*selected.lot_size:null,estimated_costs:Number($('costs').value||0)})});
    renderStreamAnalysis(result);lastAiAt=Date.now();
  }catch(err){setText('aiStatus','Analysis failed: '+err.message);}
  finally{aiBusy=false;}
}
function renderStreamAnalysis(r){
  const panel=$('aiPanel');panel.classList.remove('hidden');panel.replaceChildren();
  const title=document.createElement('div');title.className='decision-title decision-'+(r.decision||'WAIT');title.textContent=(r.decision||'WAIT').replaceAll('_',' ');panel.appendChild(title);
  const meta=document.createElement('div');meta.className='hint';meta.textContent=`Confidence: ${Number(r.confidence||0)}% · ${r.ai_enabled?'AI model: '+(r.model||'configured'):'Local fallback only — AI not configured'} · Execution: DISABLED`;panel.appendChild(meta);
  const sig=r.signal||{};const summary=document.createElement('div');summary.className='smallgrid';
  [['Underlying',sig.underlying],['Direction',sig.direction],['Option',sig.option_type],['Strike',sig.strike],['Entry',sig.entry],['Stop loss',sig.stop_loss],['Target',sig.target]].forEach(([k,v])=>{const d=document.createElement('div');d.textContent=k;const b=document.createElement('b');b.textContent=v??'Not identified';d.appendChild(b);summary.appendChild(d);});panel.appendChild(summary);
  const groups=[['Evidence',r.evidence],['Missing fields',r.missing_fields],['Contradictions',r.contradictions],['Risk checks',r.risk_checks]];
  groups.forEach(([label,items])=>{if(!Array.isArray(items)||!items.length)return;const h=document.createElement('b');h.textContent=label;panel.appendChild(h);const ul=document.createElement('ul');ul.className='decision-list';items.slice(0,8).forEach(item=>{const li=document.createElement('li');li.textContent=String(item);ul.appendChild(li);});panel.appendChild(ul);});
  if(r.timing_assessment){const timing=document.createElement('p');timing.className='hint';timing.textContent='Timing: '+r.timing_assessment;panel.appendChild(timing);}
  const warn=document.createElement('p');warn.className='hint warn';warn.textContent=r.warning||'Advisory only. Verify manually.';panel.appendChild(warn);
  setText('aiStatus',r.ai_enabled?'AI analysis complete · review the evidence':'Local extraction complete · configure a vision-capable AI model for genuine AI review');
}
$('clearTranscript').onclick=()=>{$('transcript').value='';$('screenOcr').value='';lastScreenText='';$('parsed').classList.add('hidden');$('aiPanel').classList.add('hidden');parsedSignal=null;screenFrameData=null;};

$('parseSignal').onclick=async()=>{
  const transcript=$('transcript').value.trim();if(transcript.length<5){alert('Capture or paste the speaker instructions first.');return;}
  try{parsedSignal=await api('/api/parse-signal',{method:'POST',body:JSON.stringify({transcript})});renderParsed();}
  catch(e){alert(e.message);}
};
function renderParsed(){
  const p=parsedSignal;$('parsed').classList.remove('hidden');
  $('parsed').innerHTML=`<b>Extracted details · please verify</b><div class="smallgrid"><div>Underlying<b>${p.underlying||'Missing'}</b></div><div>Direction<b>${p.direction||'Missing'}</b></div><div>Option<b>${p.option_type||'Missing'}</b></div><div>Strike<b>${p.strike??'Missing'}</b></div><div>Entry<b>${p.entry??'Missing'}</b></div><div>Stop-loss<b>${p.stop_loss??'Missing'}</b></div><div>Target<b>${p.target??'Missing'}</b></div><div>Parser<b>${p.parser||'Unknown'}</b></div></div><p class="hint">${p.warning||'Verify every field.'}</p>${p.complete?'Fields found; signal not independently validated.':'<span class="warn">Incomplete signal: do not trade.</span>'}`;
  if(p.underlying)$('underlying').value=p.underlying;
  if(p.stop_loss)$('sl').value=p.stop_loss;if(p.target)$('target').value=p.target;
  $('reason').value=`${$('reason').value}${$('reason').value?'\n':''}${transcript.slice(0,1400)}`;
  if(p.entry && executionMode()==='DEMO') $('manualLtp').value=p.entry;
  if(p.direction==='SELL')$('parsed').insertAdjacentHTML('beforeend','<p class="warn">SELL / short instruction detected. This engine only supports buying options (long CE/PE). No order will be created.</p>');
  calcRisk();
}

$('brokerSelect').onchange=()=>{selected=null;contracts=[];latestLtp=null;$('contract').innerHTML='<option value="">Load contracts after connecting</option>';$('contract').disabled=true;latestLtpAt=0;renderBrokerMode();refreshStatus();saveExecutionSettings();};
$('executionMode').onchange=()=>{renderBrokerMode();calcRisk();saveExecutionSettings();};
let liveOrdersEnabled=false;
function renderBrokerMode(){
  const b=currentBroker(),real=executionMode()==='LIVE';
  $('zerodhaPanel').classList.toggle('hidden',b!=='ZERODHA');
  $('angelPanel').classList.toggle('hidden',b!=='ANGELONE');
  $('liveControls').classList.toggle('hidden',!real);
  $('openPaper').classList.toggle('hidden',real);
  $('demoAccountWorkspace').classList.toggle('hidden',real);
  $('realAccountSummary').classList.toggle('hidden',!real);
  const armed=real&&liveOrdersEnabled;
  $('openLive').disabled=!armed;
  $('openLive').textContent=armed?'LIVE automatic route ready':'LIVE route waiting for broker / recovery';
  setText('modePill',real?`REAL AUTO · ${b} · ${armed?'ROUTE READY':'WAITING FOR CONNECTION / RECOVERY'}`:'DEMO · AUTOMATIC PAPER');
  setText('modeHelp',real
    ?(armed?'Automatic LIVE broker execution is selected. Validated presenter entries route without per-trade approval; the lifecycle manager reconciles fills and protective orders.':'LIVE mode selected; connect the chosen broker and resolve any critical recovery before entries can route.')
    :'DEMO mode uses virtual capital and simulated positions. No broker order is sent.');
  setText('liveLockState',armed
    ?'Orders are armed. Limit must be within 2% of live LTP. Estimated SL loss cannot exceed MAX_RISK_PER_TRADE. Static IP must be registered with the broker.'
    :'DEMO mode selected. NSE uses the automatic paper lifecycle; IC Markets MT5 requires a matching Demo terminal.' )
  setText('liveNotice',real
    ?(armed?'REAL ACCOUNT selected. Automatic orders execute without per-trade approval when the connected broker accepts them.':'REAL mode selected; a broker connection or recovery condition is preventing new orders.')
    :'Automatic DEMO execution is selected. Start a detected livestream to run the AI decision pipeline.');
  if(real) refreshRealAccount();
}
$('kiteLogin').onclick=()=>{window.location.href='/kite/login';};
$('angelLogin').onclick=async()=>{
  const body={client_code:$('angelClientCode').value.trim(),pin:$('angelPin').value,totp:$('angelTotp').value.trim()};
  try{const r=await api('/api/angel/connect',{method:'POST',body:JSON.stringify(body)});$('angelPin').value='';$('angelTotp').value='';setText('brokerState','Angel One connected · '+(r.name||r.client_code));await refreshStatus();}
  catch(e){setText('brokerState','Login failed: '+e.message);}
};
$('angelLogout').onclick=async()=>{try{await api('/api/angel/logout',{method:'POST'});setText('brokerState','Angel One disconnected');await refreshStatus();}catch(e){alert(e.message);}};
$('refreshStatus').onclick=refreshStatus;
async function refreshStatus(){
  try{
    const [h,b]=await Promise.all([api('/api/health'),api('/api/brokers/status')]);brokerStates=b;
    const broker=currentBroker()==='ZERODHA'?b.zerodha:b.angelone;
    setText('brokerState',broker.connected?`Connected · ${broker.client_id||broker.client_code||currentBroker()}`:(broker.api_key_configured?'API configured · login required':'API credentials missing'));
    $('brokerState').className='pill '+(broker.connected?'green':'');
    setText('serverState',h.ok?`Engine online · v${h.version}`:'Engine offline');
    maxRiskPerTrade=Number(h.max_risk_per_trade||1000); maxOpenPositions=Number(h.max_open_positions||3);
    liveOrdersEnabled=!!h.live_orders_enabled;
    aiConfigured=!!h.ai_configured;
    if(h.local_ai_configured){try{const local=await api('/api/local-ai/status');const ready=!!(local.ollama_connected&&local.vision_model_available&&local.whisper_package_installed);setText('aiStatus',ready?`Local AI ready · ${local.vision_model} + Faster-Whisper ${local.whisper_model} · shared inference lanes`:`Local AI needs attention · llama.cpp ${local.llamacpp_connected?'online':'offline'} · Qwen ${local.vision_model_available?'ready':'missing'} · Whisper package ${local.whisper_package_installed?'installed':'missing'}`);}catch(localError){setText('aiStatus','Local AI status unavailable: '+localError.message);}}else{setText('aiStatus',aiConfigured?`AI model configured · ${h.ai_model||'ready'}`:'Local AI not configured · set QP_AI_PROVIDER=LOCAL in backend/.env.');}
    renderBrokerMode();
  }catch(e){setText('serverState','Backend not responding');setText('brokerState',e.message);}
}

async function refreshRealAccount(){
  if(executionMode()!=='LIVE') return;
  const box=$('realAccountSummary');
  try{
    const r=await api(`/api/account/summary?broker=${currentBroker()}`);
    const positions=Array.isArray(r.positions)?r.positions:[];
    const safe=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const fmt=x=>x===null||x===undefined?'—':money(Number(x));
    const rows=positions.length?`<div class="table-scroll"><table><thead><tr><th>Contract</th><th>Qty</th><th>Avg</th><th>LTP</th><th>P&amp;L</th></tr></thead><tbody>${positions.map(p=>`<tr><td>${safe(p.symbol)}</td><td>${safe(p.quantity)}</td><td>${fmt(p.average_price)}</td><td>${fmt(p.last_price)}</td><td>${fmt(p.pnl)}</td></tr>`).join('')}</tbody></table></div>`:'No open broker positions returned.';
    box.innerHTML=`<b>${safe(r.broker)} · live account snapshot</b><p>Available cash: <b>${fmt(r.available_cash)}</b><br>Net funds: <b>${fmt(r.net)}</b><br>Snapshot: ${safe(r.snapshot_at)}</p>${rows}<p class="hint">${safe(r.note)}</p>`;
  }catch(e){box.textContent=`Real account data not available: ${e.message}. Check login and refresh.`;}
}
$('refreshRealAccount').onclick=refreshRealAccount;

$('loadOptions').onclick=async()=>{
  try{
    $('contract').innerHTML='<option>Loading contracts…</option>';
    const r=await api(`/api/options?underlying=${$('underlying').value}&broker=${currentBroker()}`);contracts=r.contracts||[];
    if(!contracts.length){$('contract').innerHTML='<option>No available options</option>';return;}
    $('expirySelect').innerHTML=r.expiries.map(x=>`<option value="${x}">${x}</option>`).join('');$('expirySelect').disabled=false;renderContracts();
  }catch(e){$('contract').innerHTML=`<option>${e.message}</option>`;}
};
function renderContracts(){
  const exp=$('expirySelect').value,list=contracts.filter(x=>x.expiry===exp);
  $('contract').innerHTML=list.map(x=>`<option value="${x.token}">${x.symbol} · ${x.type} · lot ${x.lot_size}</option>`).join('');$('contract').disabled=false;$('contract').onchange=selectContract;selectContract();
}
$('expirySelect').onchange=renderContracts;
function selectContract(){
  const token=Number($('contract').value);selected=contracts.find(x=>x.token===token)||null;latestLtp=null;latestLtpAt=0;
  $('subscribe').disabled=!selected||currentBroker()!=='ZERODHA';$('refreshLtp').disabled=!selected;
  if(selected){setText('quoteBox',`${selected.symbol} · ${selected.expiry} · ${selected.strike} ${selected.type} · lot ${selected.lot_size}\nTap Refresh LTP.`);calcRisk();}
}
$('underlying').onchange=()=>{contracts=[];selected=null;latestLtp=null;latestLtpAt=0;$('contract').innerHTML='<option>Load contracts again</option>';};
$('subscribe').onclick=async()=>{
  if(!selected)return;
  try{await api('/api/subscribe',{method:'POST',body:JSON.stringify({token:selected.token})});setText('quoteBox','Subscribed to Zerodha WebSocket. Waiting for live tick…');pollLtp();}
  catch(e){setText('quoteBox',e.message);}
};
$('refreshLtp').onclick=pollLtp;
async function pollLtp(){
  if(!selected)return;
  try{
    const t=await api(`/api/ltp/${selected.token}?broker=${currentBroker()}&symbol=${encodeURIComponent(selected.symbol)}`);
    latestLtp=Number(t.last_price);latestLtpAt=Date.now();setText('quoteBox',`${selected.symbol}\nLive LTP  ${money(latestLtp)}\nUpdated ${t.timestamp||''}`);
    if(!$('manualLtp').value)$('manualLtp').placeholder=`Live LTP ${latestLtp.toFixed(2)}`;
    calcRisk();
  }catch(e){setText('quoteBox',e.message);}
}
function calcRisk(){
  const entry=Number($('manualLtp').value)||latestLtp,sl=Number($('sl').value),target=Number($('target').value),lots=Number($('lots').value||1),lot=selected?.lot_size||Number($('manualLotSize')?.value||0),cost=Number($('costs').value||0);
  if(entry>0&&sl>0&&target>entry&&sl<entry&&lots>0&&lot>0){
    const qty=lots*lot,risk=(entry-sl)*qty+cost,reward=(target-entry)*qty-cost;
    $('riskCalc').innerHTML=`Entry ${money(entry)} · Qty ${qty} (${lots} lot(s))<br>Estimated loss at SL (limit ${money(maxRiskPerTrade)}) <b class="${risk<=maxRiskPerTrade?'goodtxt':'badtxt'}">${money(risk)}</b> · Gross target gain <b class="goodtxt">${money(reward)}</b><br>Risk : Reward ${risk>0?(reward/risk).toFixed(2):'—'} : 1`;
  }else{$('riskCalc').textContent='Select an exchange contract, then enter an entry premium, SL and target.';}
}
['manualLtp','sl','target','lots','costs','manualLotSize','manualStrike','manualSymbol'].forEach(id=>$(id).addEventListener('input',calcRisk));
$('openPaper').onclick=async()=>{
  if(executionMode()!=='DEMO'){alert('Switch Execution mode to Demo before opening a paper position.');return;}
  let c=selected, broker=currentBroker();
  if(!c){
    const symbol=$('manualSymbol').value.trim(),strike=Number($('manualStrike').value),lot=Number($('manualLotSize').value||0);
    if(!symbol||!(strike>0)||!Number.isInteger(lot)||lot<1||!Number($('manualLtp').value)){alert('For offline demo, enter contract label, strike, units per lot and manual entry premium.');return;}
    c={symbol,expiry:$('manualExpiry').value.trim()||'DEMO',strike,type:$('manualType').value,token:null,lot_size:lot};broker='DEMO';
  }
  const lots=Number($('lots').value||0),manual=Number($('manualLtp').value)||null;
  const body={underlying:$('underlying').value,symbol:c.symbol,expiry:c.expiry,strike:c.strike,option_type:c.type,token:c.token,lot_size:c.lot_size,quantity:lots*c.lot_size,broker,stop_loss:Number($('sl').value),target:Number($('target').value),costs:Number($('costs').value||0),manual_ltp:manual,reason:$('reason').value};
  if(!body.manual_ltp && !latestLtp){alert('Refresh live LTP first, or enter a manual demo premium.');return;}
  try{const r=await api('/api/paper/open',{method:'POST',body:JSON.stringify(body)});setText('orderMessage',`DEMO POSITION OPEN · Entry ${money(r.entry)} · estimated risk ${money(r.estimated_max_loss)}. ${r.note}`);await refreshAccount();}
  catch(e){setText('orderMessage','BLOCKED: '+e.message);}
};
$('openLive').onclick=async()=>{
  if(executionMode()!=='LIVE'||!selected){alert('Select LIVE mode and load a broker option contract first.');return;}
  if(!brokerStates[currentBroker()==='ZERODHA'?'zerodha':'angelone']?.connected){alert('Connect the selected broker first.');return;}
  if(!latestLtp){alert('Refresh and confirm a current live broker quote first. Manual prices cannot be used for live orders.');return;}
  if(!$('protectiveConfirm').checked){alert('Confirm your separate broker-side protective exit plan first.');return;}
  const phrase=prompt('This sends a REAL BUY LIMIT order. Type exactly: PLACE LIVE LIMIT ORDER');
  if(phrase===null)return;
  const px=Number($('manualLtp').value)||latestLtp,lots=Number($('lots').value||0);
  const body={broker:currentBroker(),underlying:$('underlying').value,symbol:selected.symbol,token:selected.token,lot_size:selected.lot_size,quantity:lots*selected.lot_size,limit_price:px,stop_loss:Number($('sl').value),target:Number($('target').value),protective_exit_plan_confirmed:true,confirm_phrase:phrase,reason:$('reason').value,mirror:!!$('mirrorBoth')?.checked,option_type:selected.type,strike:selected.strike};
  try{const r=await api('/api/live/order',{method:'POST',body:JSON.stringify(body)});setText('orderMessage',`LIVE ORDER REQUEST SUBMITTED · ${r.broker} · Order ID ${r.order_id||'not returned'} · Estimated SL risk ${money(r.estimated_stop_loss_risk)}. ${r.warning}`);}
  catch(e){setText('orderMessage','LIVE ORDER BLOCKED / FAILED: '+e.message);}
};
async function refreshAccount(){
  try{const a=await api('/api/paper/account');lastAccount=a;setText('capital',money(a.balance));setText('realised',money(a.realised_pnl));setText('unrealised',money(a.unrealised_pnl));renderTrades(a.trades||[]);}
  catch(e){setText('positions',e.message);}
}
function renderTrades(rows){
  const open=rows.filter(x=>x.status==='OPEN'),closed=rows.filter(x=>x.status==='CLOSED');
  const htmlSafe=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const sourceOf=x=>{const m=String(x.reason||'').match(/CHANNEL:([^·]+)/);return m?m[1].trim():(x.source||'Manual / unknown source');};
  const sourceUrlOf=x=>{const m=String(x.reason||'').match(/CHANNEL_URL:(https?:\/\/[^·\s]+)/);return m&&/^https:\/\/(www\.)?youtube\.com\//i.test(m[1])?m[1]:'';};
  const streamOf=x=>{const m=String(x.reason||'').match(/STREAM_ID:([^·]+)/);return m?m[1].trim():'';};
  const sourceHtml=x=>{const url=sourceUrlOf(x);return `${htmlSafe(sourceOf(x))}${url?` · <a class="link" href="${htmlSafe(url)}" target="_blank" rel="noopener noreferrer">YouTube channel</a>`:''}`;};
  const historyOf=x=>(x.lifecycle_events||[]).slice(0,8).map(e=>{
    const v=e.new_values?.result||{};
    if(e.event_type==='MODIFY_SL'&&Number(v.new_stop_loss)>0)return `SL → ${money(v.new_stop_loss)}`;
    if(e.event_type==='MODIFY_TARGET'&&Number(v.new_target)>0)return `Target → ${money(v.new_target)}`;
    if(e.event_type==='PARTIAL_EXIT')return `Partial exit ${Number(v.exited_quantity||0)} · ${money(v.realised_pnl||0)}`;
    if(e.event_type==='FULL_EXIT')return 'Presenter full exit';
    return String(e.event_type||'Update').replaceAll('_',' ');
  }).join(' · ');
  $('positions').innerHTML=open.length?open.map(x=>{const h=x.lifecycle_events||[],initialSl=h.length?Number(h[h.length-1].old_values?.stop_loss||x.stop_loss):Number(x.stop_loss);const pnl=(Number(x.current_ltp||x.entry)-Number(x.entry))*Number(x.quantity)-Number(x.costs);return `<div class="trade"><div class="trade-top"><b>${htmlSafe(x.underlying)} ${htmlSafe(x.symbol)}</b><span class="pill green">OPEN · PAPER</span></div><p>Source channel: <b>${sourceHtml(x)}</b> ${streamOf(x)?`· Feed ${htmlSafe(streamOf(x))}`:''}</p><p>${htmlSafe(x.broker)} · Opened ${htmlSafe(x.opened_at||'')} · Entry ${money(x.entry)} · LTP ${money(x.current_ltp)} · Initial SL ${money(initialSl)} · Current SL ${money(x.stop_loss)} · Target ${money(x.target)}</p><p>Qty ${Number(x.quantity||0)} / original ${Number(x.original_quantity||x.quantity||0)} · Estimated initial risk ${money(Math.max(0,(Number(x.entry)-initialSl)*Number(x.original_quantity||x.quantity||0)+Number(x.costs||0)))}</p><p>Open P&amp;L ${money(pnl)} · Realised so far ${money(x.realised_pnl||0)}</p>${historyOf(x)?`<p>Management history: ${htmlSafe(historyOf(x))}</p>`:''}<button class="secondary full" onclick="window.closePaper('${htmlSafe(x.id)}',${x.token?'true':'false'})">Close demo position</button></div>`;}).join(''):'No open demo positions.';
  $('journal').innerHTML=closed.length?`<table><thead><tr><th>Contract</th><th>Source channel / feed</th><th>Entry → Exit</th><th>Qty</th><th>P&amp;L</th><th>Exit / management</th><th>Times</th></tr></thead><tbody>${closed.map(x=>`<tr><td>${htmlSafe(x.symbol)}</td><td>${sourceHtml(x)} ${streamOf(x)?`<div class="hint">Feed ${htmlSafe(streamOf(x))}</div>`:''}</td><td>${money(x.entry)} → ${money(x.exit)}</td><td>${Number(x.original_quantity||x.quantity||0)}</td><td class="${Number(x.pnl)>=0?'goodtxt':'badtxt'}">${money(x.pnl)}</td><td>${htmlSafe(x.exit_reason||'')} ${historyOf(x)?`<div class="hint">${htmlSafe(historyOf(x))}</div>`:''}</td><td>${htmlSafe(x.opened_at||'')} → ${htmlSafe(x.closed_at||'')}</td></tr>`).join('')}</tbody></table>`:'No completed demo trades yet.';
}
window.closePaper=async(id,hasToken)=>{
  let manual_exit=null;if(!hasToken){const v=prompt('Enter simulated exit premium:');if(v===null)return;manual_exit=Number(v);if(!(manual_exit>0)){alert('Enter a valid premium.');return;}}
  try{const r=await api('/api/paper/close/'+id,{method:'POST',body:JSON.stringify({manual_exit})});setText('orderMessage',`Demo trade closed at ${money(r.exit)} · P&L ${money(r.pnl)}`);await refreshAccount();}
  catch(e){alert(e.message);}
};
$('refreshAccount').onclick=refreshAccount;
$('resetDemo').onclick=async()=>{if(!confirm('Delete the demo journal and reset virtual capital?'))return;try{await api('/api/paper/reset',{method:'POST'});await refreshAccount();setText('orderMessage','Demo account reset.');}catch(e){alert(e.message);}};
$('killSwitch').onclick=async()=>{try{await api('/api/live/kill',{method:'POST'});liveOrdersEnabled=false;renderBrokerMode();setText('orderMessage','Kill switch on. New live orders are blocked until you press Resume.');}catch(e){alert(e.message);}};
$('resumeTrading').onclick=async()=>{try{await api('/api/live/resume',{method:'POST'});await refreshStatus();setText('orderMessage','Global emergency stop cleared. Automatic execution is available when the selected broker or MT5 terminal is connected.');}catch(e){alert(e.message);}};
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
document.addEventListener('visibilitychange',async()=>{if(document.visibilityState==='visible'&&listenerWanted&&'wakeLock' in navigator){try{wakeLock=await navigator.wakeLock.request('screen');}catch{}}});
syncExecutionSettings().finally(()=>{renderBrokerMode();refreshStatus();});refreshAccount();setInterval(refreshAccount,5000);setInterval(()=>{if(selected)pollLtp();},5000);
