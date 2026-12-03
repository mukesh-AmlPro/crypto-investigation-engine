const API_BASE = (window.AMLPRO_API_BASE || '').replace(/\/$/,'');
const $ = id => document.getElementById(id);
let catalog = [], detected = null, currentNetwork = null, activityData = [], lastTrace = null;
function csrfToken(){const m=document.cookie.match(/(?:^|;\s*)amlpro_csrf=([^;]+)/);return m?decodeURIComponent(m[1]):'';}
async function apiRaw(path, options={}) {
  const method=(options.method||'GET').toUpperCase();
  const headers={'Accept':'application/json',...(options.headers||{})};
  if(options.body!==undefined && !(options.body instanceof FormData)) headers['Content-Type']='application/json';
  if(!['GET','HEAD','OPTIONS'].includes(method)){const t=csrfToken(); if(t) headers['X-CSRF-Token']=t;}
  return fetch(API_BASE + path, {credentials:'same-origin', ...options, method, headers});
}
function errorText(data,status){const d=data&&data.detail;if(typeof d==='string')return d;if(d&&d.message)return d.message+(d.status?' ('+d.status+')':'');if(Array.isArray(d))return d.map(x=>x.msg||JSON.stringify(x)).join('; ');return (data&&data.message)||('HTTP '+status);}
async function api(path, options={}, retried=false) {
  const response = await apiRaw(path, options);
  const text = await response.text(); let data; try { data = text ? JSON.parse(text) : {}; } catch { data = {detail:text}; }
  if (response.status===403 && data.detail && data.detail.code==='step_up_required' && !retried) {
    if (await requestStepUp()) return api(path, options, true);
  }
  if (response.status===401 && signedInUser && !path.startsWith('/api/v1/auth/')) { signedInUser=null; msg($('loginMessage'),errorText(data,401)+'. Please sign in again.','error'); showAuth('login'); }
  if (!response.ok) { const err=new Error(errorText(data,response.status)); err.status=response.status; throw err; }
  return data;
}
let stepUpResolver=null;
function requestStepUp(){
 const usesMfa=!!(signedInUser&&signedInUser.mfa_enabled);
 $('stepUpPrompt').textContent=usesMfa?'Enter the 6-digit code from your authenticator app (or a recovery code) to continue.':'Re-enter your password to continue.';
 $('stepUpInput').type=usesMfa?'text':'password';$('stepUpInput').inputMode=usesMfa?'numeric':'text';$('stepUpInput').value='';
 $('stepUpMessage').classList.add('hidden');$('stepUpModal').classList.remove('hidden');$('stepUpInput').focus();
 return new Promise(resolve=>{stepUpResolver=resolve;});
}
function closeStepUp(result){$('stepUpModal').classList.add('hidden');$('stepUpInput').value='';if(stepUpResolver){stepUpResolver(result);stepUpResolver=null;}}
document.addEventListener('DOMContentLoaded',()=>{
 $('stepUpForm').addEventListener('submit',async e=>{e.preventDefault();
  const value=$('stepUpInput').value.trim(),usesMfa=!!(signedInUser&&signedInUser.mfa_enabled);
  try{await api('/api/v1/auth/step-up',{method:'POST',body:JSON.stringify(usesMfa?{code:value}:{password:value})},true);closeStepUp(true);}
  catch(err){msg($('stepUpMessage'),err.message,'error');$('stepUpInput').value='';}
 });
 $('stepUpCancel').addEventListener('click',()=>closeStepUp(false));
});
function msg(el,text,type=''){el.textContent=text;el.className='message'+(type?' '+type:'');el.classList.remove('hidden');}
function short(v){return v ? String(v).length>20 ? String(v).slice(0,10)+'…'+String(v).slice(-7) : String(v) : '—';}
function csvEscape(v){return '"'+String(v??'').replace(/"/g,'""')+'"';}
async function init(){
 try{
  const [health,cat,available] = await Promise.all([api('/health'),api('/api/v1/networks/catalog'),api('/api/v1/networks/available').catch(e=>({count:0,networks:[],status:'unavailable',note:e.message}))]);
  $('apiState').textContent='API connected'; $('apiState').previousElementSibling?.classList.add('dot');
  catalog=cat.networks||[]; $('networkCount').textContent=cat.count??catalog.length; $('implementedCount').textContent=cat.implemented_count??'—'; $('configuredCount').textContent=available.count??0; $('configuredNote').textContent=available.note||available.status||'Configuration status';
  $('networkSummary').textContent=(cat.implemented_count||0)+' implemented · '+(cat.planned_count||0)+' planned';
  $('txNetwork').innerHTML=catalog.filter(n=>n.adapter_implemented).map(n=>'<option value="'+escapeHtml(n.id)+'">'+escapeHtml(n.name||n.id)+'</option>').join('');
  $('networkList').innerHTML=catalog.map(n=>'<div class="network"><strong>'+escapeHtml(n.name||n.id)+'</strong><span class="tag '+(n.adapter_implemented?'live':'plan')+'">'+(n.adapter_implemented?'Implemented':'Roadmap')+'</span></div>').join('');
 }catch(e){$('apiState').textContent='API unavailable';$('networkCount').textContent='—';$('implementedCount').textContent='—';$('configuredCount').textContent='—';$('networkList').innerHTML='<div class="empty">Could not load network catalog: '+escapeHtml(e.message)+'</div>';}
}
function escapeHtml(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
$('detectForm').addEventListener('submit',async e=>{
 e.preventDefault(); const address=$('address').value.trim(); if(!address)return;
 $('detectBtn').disabled=true; $('detectBtn').textContent='Detecting…'; $('candidateArea').classList.add('hidden');
 try{
  detected=await api('/api/v1/networks/detect',{method:'POST',body:JSON.stringify({address})});
  const candidates=detected.candidates||detected.networks||detected.matches||[];
  const list=candidates.map(x=>typeof x==='string'?{network_id:x,name:x}:x);
  if(!list.length){msg($('detectMessage'),'No network candidates returned. Verify the address format or select a supported chain manually.','error');return;}
  $('networkSelect').innerHTML=list.map(x=>{const id=x.network_id||x.id||x.network||x.name;return '<option value="'+escapeHtml(id)+'">'+escapeHtml(x.name||id)+'</option>';}).join('');
  currentNetwork=list[0].network_id||list[0].id||list[0].network||list[0].name;
  $('candidateArea').classList.remove('hidden'); $('networkHelp').textContent=detected.notice||'Address format detection is not proof that a provider is configured or reachable.';
  msg($('detectMessage'),(list.length>1?'Multiple possible networks found. Choose the correct chain.':'Network candidate found. Confirm the network before querying.')+' '+list.map(x=>x.name||x.network_id||x.id).join(', '),'success');
 }catch(err){msg($('detectMessage'),err.message,'error');}
 finally{$('detectBtn').disabled=false;$('detectBtn').textContent='Detect network';}
});
$('networkSelect').addEventListener('change',e=>currentNetwork=e.target.value);
const EVM_IDS=['ethereum','bnb-smart-chain','polygon','arbitrum-one','optimism','avalanche-c','base','sonic'];
const NATIVE={bitcoin:'BTC',tron:'TRX',solana:'SOL',ethereum:'ETH','bnb-smart-chain':'BNB',polygon:'POL','arbitrum-one':'ETH',optimism:'ETH','avalanche-c':'AVAX',base:'ETH',sonic:'S'};
function walletEndpoints(id,address){
 const a=encodeURIComponent(address);
 if(id==='tron')return{activity:'/api/v1/tron/address/'+a+'/history?limit=100&only_confirmed=true',balance:'/api/v1/tron/balance/'+a,source:'TronGrid-compatible provider'};
 if(id==='bitcoin')return{activity:'/api/v1/bitcoin/address/'+a+'/transactions?limit=100',balance:'/api/v1/bitcoin/balance/'+a,source:'Esplora provider'};
 if(id==='solana')return{activity:'/api/v1/solana/address/'+a+'/transactions?limit=100',balance:'/api/v1/solana/balance/'+a,source:'Solana JSON-RPC'};
 if(EVM_IDS.includes(id))return{activity:'/api/v1/evm/'+id+'/address/'+a+'/indexed-activity?limit=200',balance:'/api/v1/evm/'+id+'/balance/'+a,source:'local AMLPro index + RPC balance',indexed:true};
 return null;
}
function txEndpoint(id,hash){const h=encodeURIComponent(hash);
 if(['bitcoin','tron','solana'].includes(id))return '/api/v1/'+id+'/transaction/'+h;
 if(EVM_IDS.includes(id))return '/api/v1/evm/'+id+'/transaction/'+h;return null;}
function pickList(result){if(Array.isArray(result))return result;return result.transactions||result.activities||result.signatures||result.history||result.activity||result.items||result.transfers||[];}
function balanceText(b){if(!b)return'';const v=b.balance??b.balance_decimal??b.amount??b.balance_btc??b.balance_trx??b.balance_sol??b.balance_eth??b.native_balance;const sym=b.asset||b.symbol||b.native_symbol||NATIVE[currentNetwork]||'';return v!==undefined&&v!==null?String(v)+' '+sym:'';}
$('loadActivity').addEventListener('click',async()=>{
 const address=$('address').value.trim(), n=$('networkSelect').value; currentNetwork=n;
 const id=String(n).toLowerCase(), ep=walletEndpoints(id,address);
 $('loadActivity').disabled=true; $('loadActivity').textContent='Loading…'; $('activityRows').innerHTML='<tr><td colspan="6" class="empty">Querying configured provider…</td></tr>';
 $('walletSummary').classList.add('hidden');
 try{
  if(!ep)throw new Error('Wallet investigation is not implemented for '+n+' yet. No unsupported history is fabricated.');
  const [result,bal]=await Promise.all([api(ep.activity),api(ep.balance).catch(e=>({error:e.message}))]);
  activityData=pickList(result);
  renderActivity(activityData,address); $('investigationState').textContent='Loaded'; $('activityCaption').textContent=n+' · '+address;
  const bt=bal.error?'Balance unavailable: '+bal.error:balanceText(bal);
  $('walletSummary').innerHTML='<strong>'+escapeHtml(n)+'</strong> · <span title="'+escapeHtml(address)+'">'+escapeHtml(short(address))+'</span><br>Balance: '+escapeHtml(bt||'—')+'<br>Activity records loaded: '+activityData.length+' · Source: '+escapeHtml(result.source||ep.source);
  $('walletSummary').classList.remove('hidden');
  let note=(result.complete_history===false?'Provider history may be incomplete. ':'')+(result.note||result.coverage_note||'Results reflect the configured provider and endpoint coverage.');
  if(ep.indexed&&!activityData.length)note='No activity for this address in the local '+n+' index. EVM history comes from AMLPro\'s own index: an administrator must index the relevant block range first (POST /api/v1/evm/'+id+'/index/next). Balance is read live from RPC.';
  $('activityMessage').textContent=note;
  $('exportActivity').disabled=!activityData.length; $('exportReport').disabled=!activityData.length;
 }catch(err){activityData=[];$('exportActivity').disabled=true;$('exportReport').disabled=true;$('activityRows').innerHTML='<tr><td colspan="6" class="empty">'+escapeHtml(err.message)+'</td></tr>';$('activityMessage').textContent='';}
 finally{$('loadActivity').disabled=false;$('loadActivity').textContent='Investigate wallet';}
});
function txOf(x){return x.tx_hash||x.txid||x.transaction_hash||x.hash||x.signature||'';}
function directionOf(x,address){
 if(x.direction)return x.direction;if(x.incoming)return'Incoming';if(x.outgoing)return'Outgoing';
 const me=String(address||'').toLowerCase(),from=String(x.from_address||x.from||'').toLowerCase(),to=String(x.to_address||x.to||'').toLowerCase();
 if(me&&from===me&&to===me)return'Self';if(me&&from===me)return'Outgoing';if(me&&to===me)return'Incoming';return'—';}
function renderActivity(rows,address){
 if(!rows.length){$('activityRows').innerHTML='<tr><td colspan="6" class="empty">No transactions returned for the requested address.</td></tr>';return;}
 $('activityRows').innerHTML=rows.map((x,i)=>{const tx=txOf(x)||'—';const dir=directionOf(x,address);const counter=dir==='Outgoing'?(x.to_address||x.to):dir==='Incoming'?(x.from_address||x.from):'';const asset=x.asset||x.token_symbol||x.symbol||x.token_name||NATIVE[currentNetwork]||'—';const value=x.amount??x.value??x.amount_decimal??x.amount_raw??x.raw_amount??'—';const block=x.block_height??x.block_number??x.block??x.slot??'—';let time=x.timestamp||x.block_timestamp||x.block_time||x.confirmed_at||'—';if(typeof time==='number')time=new Date(time*(time<1e12?1000:1)).toISOString();const status=x.status||x.confirmation_status||(x.confirmed===true?'confirmed':x.confirmed===false?'unconfirmed':'provider data');
  return '<tr><td title="'+escapeHtml(tx)+'">'+escapeHtml(short(tx))+'</td><td>'+escapeHtml(dir)+(counter?'<br><span class="muted" title="'+escapeHtml(counter)+'">'+escapeHtml(short(counter))+'</span>':'')+'</td><td>'+escapeHtml(asset+' / '+value)+'</td><td>'+escapeHtml(String(block)+' / '+String(time))+'</td><td>'+escapeHtml(String(status))+'</td><td>'+(tx!=='—'?'<button class="btn secondary" type="button" data-row="'+i+'" title="Add this transaction to the open case as evidence">+ Case</button>':'')+'</td></tr>';}).join('');
 $('activityRows').querySelectorAll('[data-row]').forEach(b=>b.addEventListener('click',()=>{const x=rows[Number(b.dataset.row)];addReferenceToCase('transaction_hash',(currentNetwork||'')+' transaction',txOf(x),'Added from wallet investigation of '+($('address').value.trim())+' · '+JSON.stringify(x).slice(0,1500));}));
}
async function addReferenceToCase(type,label,reference,description){
 if(!selectedCaseId){msg($('investigateMessage'),'Open a case first (Investigation case management → Open), then add evidence to it.','error');return;}
 try{await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence',{method:'POST',body:JSON.stringify({evidence_type:type,label:label.slice(0,180),reference:String(reference).slice(0,2000),description:(description||'').slice(0,5000)})});
  msg($('investigateMessage'),'Added to case '+selectedCaseId+': '+short(reference),'success');await openCase(selectedCaseId);}
 catch(e){msg($('investigateMessage'),e.message,'error');}
}
$('walletToCase').addEventListener('click',()=>{const a=$('address').value.trim();if(!a||!currentNetwork){msg($('investigateMessage'),'Investigate a wallet first.','error');return;}addReferenceToCase('wallet_address',currentNetwork+' wallet',a,$('walletSummary').textContent);});
$('newCaseFromWallet').addEventListener('click',()=>{const a=$('address').value.trim();if(!a){msg($('investigateMessage'),'Enter a wallet address first.','error');return;}
 $('caseAddress').value=a;$('caseNetwork').value=currentNetwork||$('networkSelect').value||'';if(!$('caseTitle').value)$('caseTitle').value='Wallet investigation '+short(a);document.getElementById('cases').scrollIntoView({behavior:'smooth'});$('caseTitle').focus();});
let lastTx=null;
$('txForm').addEventListener('submit',async e=>{e.preventDefault();
 const id=$('txNetwork').value,hash=$('txHash').value.trim(),path=txEndpoint(id,hash);
 if(!path){msg($('txMessage'),'Transaction lookup is not implemented for '+id+'.','error');return;}
 $('txLookup').disabled=true;
 try{lastTx=await api(path);$('txResult').textContent=JSON.stringify(lastTx,null,2);$('txResult').classList.remove('hidden');$('txToCase').disabled=false;msg($('txMessage'),'Transaction loaded from the configured '+id+' provider.','success');}
 catch(err){lastTx=null;$('txResult').classList.add('hidden');$('txToCase').disabled=true;msg($('txMessage'),err.message,'error');}
 finally{$('txLookup').disabled=false;}
});
$('txToCase').addEventListener('click',()=>{if(!lastTx)return;const id=$('txNetwork').value;currentNetwork=currentNetwork||id;
 if(!selectedCaseId){msg($('txMessage'),'Open a case first, then add the transaction.','error');return;}
 addReferenceToCase('transaction_hash',id+' transaction',$('txHash').value.trim(),JSON.stringify(lastTx).slice(0,4800)).then(()=>msg($('txMessage'),'Added to case '+selectedCaseId,'success'));});
function renderTraceGraph(trace){
 const nodes=trace?.trace?.nodes||[], edges=trace?.trace?.edges||[];
 const svg=document.querySelector('#fundflow svg'); if(!svg)return;
 if(!nodes.length){svg.innerHTML='<text x="260" y="120" text-anchor="middle" class="nodeText">No trace nodes returned</text>';return;}
 const maxHop=Math.max(1,...nodes.map(n=>Number(n.hop)||0)), grouped={};
 nodes.forEach(n=>(grouped[n.hop]??=[]).push(n));
 const positions={}; Object.entries(grouped).forEach(([hop,items])=>items.forEach((n,i)=>{
   const x=55+(Number(hop)/maxHop)*410, y=120+(i-(items.length-1)/2)*Math.min(68,150/Math.max(1,items.length));
   positions[n.address]={x,y,node:n};
 }));
 let out='';
 edges.forEach(e=>{const a=positions[e.from_address],b=positions[e.to_address];if(a&&b)out+='<line class="edge" x1="'+a.x+'" y1="'+a.y+'" x2="'+b.x+'" y2="'+b.y+'"/>';});
 Object.values(positions).forEach(p=>{const seed=p.node.hop===0;out+='<circle class="node '+(seed?'seed':'')+'" cx="'+p.x+'" cy="'+p.y+'" r="'+(seed?22:17)+'"/><text class="nodeText" x="'+p.x+'" y="'+(p.y+36)+'" text-anchor="middle">'+escapeHtml(short(p.node.address))+'</text>';});
 svg.innerHTML=out; svg.setAttribute('aria-label',nodes.length+' traced wallet nodes and '+edges.length+' transfer edges');
}
function download(name,content,type){const blob=new Blob([content],{type});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);}
$('exportActivity').addEventListener('click',()=>{if(!activityData.length)return;const keys=[...new Set(activityData.flatMap(x=>Object.keys(x)))];const rows=[keys.map(csvEscape).join(','),...activityData.map(x=>keys.map(k=>csvEscape(typeof x[k]==='object'?JSON.stringify(x[k]):x[k])).join(','))];download('amlpro-wallet-activity.csv',rows.join('\n'),'text/csv');});
$('exportReport').addEventListener('click',()=>{if(!activityData.length)return;download('amlpro-investigation.json',JSON.stringify({product:'AMLPro Crypto Investigator',exported_at:new Date().toISOString(),network:currentNetwork,address:$('address').value.trim(),activity:activityData,coverage_note:$('activityMessage').textContent},null,2),'application/json');});
$('traceBtn').addEventListener('click',async()=>{
 const seed=$('address').value.trim(),contract=$('tokenContract').value.trim();if(!seed||!contract){msg($('traceMessage'),'Enter a seed wallet address above and a TRC-20 contract address.','error');return;}
 $('traceBtn').disabled=true;$('traceBtn').textContent='Tracing…';
 try{lastTrace=await api('/api/v1/investigations/tron/indexed-fund-flow',{method:'POST',body:JSON.stringify({seed_address:seed,contract_address:contract,direction:$('traceDirection').value,max_hops:Number($('traceHops').value),max_nodes:100,max_transactions:5000})});const d=lastTrace.dataset||{};msg($('traceMessage'),'Trace completed. '+(d.scanned_transactions??0)+' indexed transactions scanned; '+(d.total_transactions??0)+' total in dataset. Source: '+(d.source||'local index')+'. '+(d.truncated?'Dataset was truncated.':'Dataset was not truncated.'),'success');renderTraceGraph(lastTrace);download('amlpro-tron-fund-flow.json',JSON.stringify(lastTrace,null,2),'application/json');}catch(err){msg($('traceMessage'),err.message,'error');}
 finally{$('traceBtn').disabled=false;$('traceBtn').textContent='Trace indexed fund flow';}
});
// Authentication bootstraps the workspace after a valid session is confirmed.
let selectedCaseId=null;
function caseDate(v){try{return new Date(v).toLocaleString();}catch{return v||'—';}}
async function refreshCases(){
 try{const data=await api('/api/v1/cases?limit=100');const rows=data.items||[];
 $('caseRows').innerHTML=rows.length?rows.map(x=>'<tr><td>'+escapeHtml(x.id)+'</td><td>'+escapeHtml(x.title)+'<br><span class="muted">'+escapeHtml(short(x.subject_address))+' · '+escapeHtml(x.network)+'</span></td><td>'+escapeHtml(x.priority)+'</td><td>'+escapeHtml(x.status)+'</td><td>'+escapeHtml(x.assigned_to||'—')+'</td><td>'+escapeHtml(caseDate(x.updated_at))+'</td><td><button class="btn secondary" type="button" data-case-id="'+escapeHtml(x.id)+'">Open</button></td></tr>').join(''):'<tr><td colspan="7" class="empty">No cases yet. Create the first investigation case above.</td></tr>';
 $('caseRows').querySelectorAll('[data-case-id]').forEach(b=>b.addEventListener('click',()=>openCase(b.dataset.caseId)));
 }catch(e){$('caseRows').innerHTML='<tr><td colspan="7" class="empty">'+escapeHtml(e.message)+'</td></tr>';}
}
async function openCase(id){
 try{const x=await api('/api/v1/cases/'+encodeURIComponent(id));selectedCaseId=id;$('caseDetail').classList.remove('hidden');$('selectedCaseTitle').textContent=x.title;$('selectedCaseMeta').textContent=x.id+' · '+x.network+' · '+x.subject_address;$('caseStatus').value=x.status;
 $('caseNotes').textContent=(x.notes||[]).map(n=>caseDate(n.created_at)+' · '+n.author+'\n'+n.body).join('\n\n')||'No notes yet';
 $('caseEvidence').textContent=(x.evidence||[]).map(v=>v.label+' ['+v.evidence_type+']\n'+v.reference+'\n'+v.description).join('\n\n')||'No evidence references yet';
 renderEvidenceFiles(x.evidence_files||[]);
 $('caseEvents').textContent=(x.events||[]).map(v=>caseDate(v.created_at)+' · '+v.event_type+' · '+v.actor+' · '+JSON.stringify(v.details)).join('\n')||'No events yet';
 }catch(e){msg($('caseMessage'),e.message,'error');}
}
function fmtBytes(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';}
function renderEvidenceFiles(files){
 if(!files.length){$('evidenceFiles').textContent='No evidence files yet';return;}
 $('evidenceFiles').innerHTML=files.map(f=>'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;padding:6px 0;border-bottom:1px solid #203149"><div><strong>'+escapeHtml(f.original_filename)+'</strong> · '+fmtBytes(f.size_bytes)+' · <span class="tag '+(f.scan_status==='clean'?'live':'plan')+'">'+escapeHtml((f.scan_status||'not_scanned').replace('_',' '))+'</span>'+(f.legal_hold?' · <span class="tag plan">LEGAL HOLD</span>':'')+'<br><span class="muted" style="font-size:11px">SHA-256 '+escapeHtml(f.sha256)+'<br>'+escapeHtml(f.uploaded_by)+' · '+escapeHtml(caseDate(f.uploaded_at))+' · last check: '+escapeHtml(f.last_verification_result||'—')+'</span></div><div class="formrow">'+(f.available?'<button class="btn secondary" type="button" data-dl="'+escapeHtml(f.id)+'" data-name="'+escapeHtml(f.original_filename)+'">Download</button><button class="btn secondary" type="button" data-verify="'+escapeHtml(f.id)+'">Verify</button>':'<span class="tag">Deleted</span>')+'</div></div>').join('');
 $('evidenceFiles').querySelectorAll('[data-dl]').forEach(b=>b.addEventListener('click',()=>downloadEvidence(b.dataset.dl,b.dataset.name)));
 $('evidenceFiles').querySelectorAll('[data-verify]').forEach(b=>b.addEventListener('click',()=>verifyEvidence(b.dataset.verify)));
}
async function downloadEvidence(fileId,name){
 try{const r=await apiRaw('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence/files/'+encodeURIComponent(fileId)+'/download');
  if(!r.ok){let d={};try{d=await r.json();}catch{}throw new Error(errorText(d,r.status));}
  const blob=await r.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name||'evidence.bin';a.click();URL.revokeObjectURL(url);
  msg($('caseMessage'),'Downloaded '+name+' · integrity verified (SHA-256 '+(r.headers.get('X-Evidence-SHA256')||'')+')','success');await openCase(selectedCaseId);
 }catch(e){msg($('caseMessage'),e.message,'error');}
}
async function verifyEvidence(fileId){
 try{const v=await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence/files/'+encodeURIComponent(fileId)+'/verify');
  msg($('caseMessage'),v.intact?'Integrity verified: stored file matches recorded SHA-256.':'INTEGRITY FAILURE: '+v.status,v.intact?'success':'error');await openCase(selectedCaseId);
 }catch(e){msg($('caseMessage'),e.message,'error');}
}
$('uploadEvidenceFile').addEventListener('click',async()=>{
 if(!selectedCaseId)return;const f=$('evidenceFile').files[0];if(!f){msg($('caseMessage'),'Choose a file to upload.','error');return;}
 const fd=new FormData();fd.append('file',f);fd.append('label',$('evidenceFileLabel').value);
 $('uploadEvidenceFile').disabled=true;
 try{const r=await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence/files',{method:'POST',body:fd});$('evidenceFile').value='';$('evidenceFileLabel').value='';msg($('caseMessage'),'Stored '+r.original_filename+' in the encrypted vault. SHA-256 '+r.sha256,'success');await openCase(selectedCaseId);}
 catch(e){msg($('caseMessage'),e.message,'error');}finally{$('uploadEvidenceFile').disabled=false;}
});
$('verifyAllEvidence').addEventListener('click',async()=>{
 if(!selectedCaseId)return;
 try{const r=await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence/verify',{method:'POST'});msg($('caseMessage'),r.files_checked+' file(s) checked · '+(r.all_intact?'all intact':r.failures+' INTEGRITY FAILURE(S)'),r.all_intact?'success':'error');await openCase(selectedCaseId);}
 catch(e){msg($('caseMessage'),e.message,'error');}
});
$('caseForm').addEventListener('submit',async e=>{e.preventDefault();const payload={title:$('caseTitle').value,description:$('caseDescription').value,subject_address:$('caseAddress').value,network:$('caseNetwork').value,priority:$('casePriority').value,assigned_to:$('caseAssignee').value};
 try{const x=await api('/api/v1/cases',{method:'POST',body:JSON.stringify(payload)});msg($('caseMessage'),'Created '+x.id,'success');$('caseForm').reset();await refreshCases();await openCase(x.id);}catch(err){msg($('caseMessage'),err.message,'error');}
});
$('refreshCases').addEventListener('click',refreshCases);
$('saveCaseStatus').addEventListener('click',async()=>{if(!selectedCaseId)return;try{await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId),{method:'PATCH',body:JSON.stringify({status:$('caseStatus').value})});await refreshCases();await openCase(selectedCaseId);msg($('caseMessage'),'Case status updated.','success');}catch(e){msg($('caseMessage'),e.message,'error');}});
$('addCaseNote').addEventListener('click',async()=>{if(!selectedCaseId)return;try{await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/notes',{method:'POST',body:JSON.stringify({author:$('noteAuthor').value,body:$('caseNote').value})});$('caseNote').value='';await refreshCases();await openCase(selectedCaseId);}catch(e){msg($('caseMessage'),e.message,'error');}});
$('addCaseEvidence').addEventListener('click',async()=>{if(!selectedCaseId)return;try{await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence',{method:'POST',body:JSON.stringify({evidence_type:$('evidenceType').value,label:$('evidenceLabel').value,reference:$('evidenceRef').value,created_by:$('evidenceAuthor').value})});$('evidenceLabel').value='';$('evidenceRef').value='';await refreshCases();await openCase(selectedCaseId);}catch(e){msg($('caseMessage'),e.message,'error');}});


let signedInUser=null, pendingMfaToken=null, enrollReturnsToApp=false;
function showAuth(mode){
 $('appShell').classList.add('hidden');$('authScreen').classList.remove('hidden');
 $('loginForm').classList.toggle('hidden',mode!=='login');$('mfaForm').classList.toggle('hidden',mode!=='mfa');$('forgotForm').classList.add('hidden');if(mode!=='none')$('resetForm').classList.add('hidden');$('enrollPanel').classList.toggle('hidden',mode!=='enroll');
 if(mode==='enroll'){['enrollStep2','enrollStep3'].forEach(id=>$(id).classList.add('hidden'));$('enrollStep1').classList.remove('hidden');$('enrollPassword').value='';$('enrollCode').value='';$('enrollCancel').classList.toggle('hidden',!enrollReturnsToApp);
  $('enrollIntro').textContent=enrollReturnsToApp?'Add a second factor to your account. You will need it at every sign-in.':'Your role requires multi-factor authentication. Set it up now to continue.';}
 if(mode==='mfa')$('mfaCode').focus();
}
async function bootAuthenticatedWorkspace(){
 try{
  const data=await api('/api/v1/auth/me');signedInUser=data.user;
  if(data.mfa_enrollment_required){enrollReturnsToApp=false;showAuth('enroll');return;}
  $('authScreen').classList.add('hidden');$('appShell').classList.remove('hidden');
  $('currentUser').textContent=signedInUser.display_name+' · '+signedInUser.role.replaceAll('_',' ');
  $('noteAuthor').value=signedInUser.email;$('evidenceAuthor').value=signedInUser.email;
  $('noteAuthor').readOnly=true;$('evidenceAuthor').readOnly=true;
  const isAdmin=signedInUser.role==='admin';
  $('userAdmin').style.display=isAdmin?'block':'none';$('auditAdmin').style.display=isAdmin?'block':'none';
  $('saveCaseStatus').style.display=['admin','senior_analyst'].includes(signedInUser.role)?'inline-block':'none';
  $('caseStatus').disabled=!['admin','senior_analyst'].includes(signedInUser.role);
  await Promise.all([init(),refreshCases(),refreshMfaStatus(),refreshSessions(),checkDocs()]);if(isAdmin){await refreshUsers();await refreshAudit();}
 }catch(e){showAuth('login');}
}
$('loginForm').addEventListener('submit',async e=>{
 e.preventDefault();$('loginButton').disabled=true;$('loginButton').textContent='Signing in…';
 try{const r=await api('/api/v1/auth/login',{method:'POST',body:JSON.stringify({email:$('loginEmail').value,password:$('loginPassword').value})});$('loginPassword').value='';
  if(r.mfa_required){pendingMfaToken=r.mfa_token;$('mfaCode').value='';msg($('loginMessage'),'Password accepted. Second factor required.','success');showAuth('mfa');return;}
  msg($('loginMessage'),'Signed in successfully. Loading workspace…','success');await bootAuthenticatedWorkspace();}
 catch(err){msg($('loginMessage'),err.message,'error');}
 finally{$('loginButton').disabled=false;$('loginButton').textContent='Sign in securely';}
});
$('mfaForm').addEventListener('submit',async e=>{
 e.preventDefault();$('mfaButton').disabled=true;
 try{const r=await api('/api/v1/auth/mfa/verify',{method:'POST',body:JSON.stringify({mfa_token:pendingMfaToken,code:$('mfaCode').value.trim()})});pendingMfaToken=null;
  msg($('loginMessage'),'Verified.'+(r.recovery_codes_remaining<=3?' Only '+r.recovery_codes_remaining+' recovery codes left — generate new ones in Account security.':''),r.recovery_codes_remaining<=3?'error':'success');await bootAuthenticatedWorkspace();}
 catch(err){msg($('loginMessage'),err.message,'error');if(err.status===429||/expired/i.test(err.message)){pendingMfaToken=null;showAuth('login');}}
 finally{$('mfaButton').disabled=false;$('mfaCode').value='';}
});
$('mfaCancel').addEventListener('click',()=>{pendingMfaToken=null;$('loginMessage').classList.add('hidden');showAuth('login');});
$('enrollStart').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/auth/mfa/enroll/start',{method:'POST',body:JSON.stringify({password:$('enrollPassword').value})});$('enrollPassword').value='';
  $('enrollSecret').textContent=r.secret.replace(/(.{4})/g,'$1 ').trim();$('enrollUri').textContent=r.otpauth_uri;$('enrollStep1').classList.add('hidden');$('enrollStep2').classList.remove('hidden');$('enrollCode').focus();}
 catch(e){msg($('loginMessage'),e.message,'error');}
});
$('enrollConfirm').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/auth/mfa/enroll/confirm',{method:'POST',body:JSON.stringify({code:$('enrollCode').value.trim()})});
  $('recoveryCodes').textContent=r.recovery_codes.join('\n');$('enrollStep2').classList.add('hidden');$('enrollStep3').classList.remove('hidden');$('enrollCancel').classList.add('hidden');$('loginMessage').classList.add('hidden');}
 catch(e){msg($('loginMessage'),e.message,'error');}
});
$('enrollDone').addEventListener('click',async()=>{$('recoveryCodes').textContent='';await bootAuthenticatedWorkspace();});
$('enrollCancel').addEventListener('click',async()=>{await bootAuthenticatedWorkspace();});
$('logoutButton').addEventListener('click',async()=>{try{await api('/api/v1/auth/logout',{method:'POST'});}catch{}signedInUser=null;$('loginPassword').value='';$('loginMessage').classList.add('hidden');showAuth('login');});
async function refreshMfaStatus(){
 try{const s=await api('/api/v1/auth/mfa/status');
  $('mfaBadge').textContent=s.enabled?'MFA ON':'MFA OFF';$('mfaBadge').className='tag '+(s.enabled?'live':'plan');
  $('mfaStatusText').textContent=s.enabled?'Enabled since '+caseDate(s.enabled_at)+' · '+s.recovery_codes_remaining+' recovery codes remaining'+(s.required_for_role?' · required for your role':''):'Not enabled. Multi-factor authentication strongly reduces account-takeover risk.';
  $('enableMfa').classList.toggle('hidden',s.enabled);$('regenCode').classList.toggle('hidden',!s.enabled);$('regenCodes').classList.toggle('hidden',!s.enabled);
 }catch(e){$('mfaStatusText').textContent=e.message;}
}
$('enableMfa').addEventListener('click',()=>{enrollReturnsToApp=true;showAuth('enroll');});
$('regenCodes').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/auth/mfa/recovery-codes',{method:'POST',body:JSON.stringify({code:$('regenCode').value.trim()})});$('regenCode').value='';
  $('regenOutput').textContent='New recovery codes (previous codes no longer work):\n'+r.recovery_codes.join('\n');$('regenOutput').classList.remove('hidden');await refreshMfaStatus();}
 catch(e){msg($('securityMessage'),e.message,'error');}
});
$('passwordForm').addEventListener('submit',async e=>{
 e.preventDefault();
 try{await api('/api/v1/auth/password/change',{method:'POST',body:JSON.stringify({current_password:$('currentPassword').value,new_password:$('newPassword').value})});
  $('passwordForm').reset();signedInUser=null;msg($('loginMessage'),'Password changed. All sessions were signed out — sign in with your new password.','success');showAuth('login');}
 catch(err){msg($('securityMessage'),err.message,'error');}
});
async function checkDocs(){try{const r=await fetch(API_BASE+'/',{credentials:'same-origin'});const d=await r.json();if(d.api_docs==='disabled')$('apiDocsLink').classList.add('hidden');}catch{}}
async function refreshSessions(){
 try{const d=await api('/api/v1/auth/sessions');const items=d.items||[];
  $('sessionPolicy').textContent=d.idle_timeout_minutes>0?'Sessions end after '+d.idle_timeout_minutes+' minutes of inactivity':'Idle timeout disabled';
  $('sessionList').innerHTML=items.map(x=>'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #203149"><span>'+(x.current?'<span class="tag live">This device</span> ':'')+escapeHtml(x.ip||'unknown IP')+' · '+escapeHtml(short(x.user_agent)||'unknown client')+'<br><span class="muted" style="font-size:11px">Signed in '+escapeHtml(caseDate(x.created_at))+' · last active '+escapeHtml(caseDate(x.last_seen_at||x.created_at))+(x.mfa_method?' · '+escapeHtml(x.mfa_method):'')+'</span></span>'+(x.current?'':'<button class="btn secondary" type="button" data-session="'+escapeHtml(x.id)+'">Revoke</button>')+'</div>').join('')||'No active sessions';
  $('sessionList').querySelectorAll('[data-session]').forEach(b=>b.addEventListener('click',async()=>{try{await api('/api/v1/auth/sessions/'+encodeURIComponent(b.dataset.session),{method:'DELETE'});await refreshSessions();}catch(e){msg($('securityMessage'),e.message,'error');}}));
 }catch(e){$('sessionList').textContent=e.message;}
}
$('revokeOtherSessions').addEventListener('click',async()=>{try{await api('/api/v1/auth/sessions/revoke-others',{method:'POST'});msg($('securityMessage'),'All other sessions were signed out.','success');await refreshSessions();}catch(e){msg($('securityMessage'),e.message,'error');}});
async function refreshAudit(){
 try{const d=await api('/api/v1/audit/events?limit=100');const rows=d.items||[];
  $('auditRows').innerHTML=rows.length?rows.map(x=>'<tr><td>'+escapeHtml(caseDate(x.created_at))+'</td><td>'+escapeHtml(x.actor_email||'—')+'<br><span class="muted">'+escapeHtml(x.actor_role||'')+'</span></td><td>'+escapeHtml(x.action)+'</td><td><span class="tag '+(x.outcome==='success'?'live':'plan')+'">'+escapeHtml(x.outcome)+'</span></td><td>'+escapeHtml(x.target_type?x.target_type+': '+short(x.target_id):'—')+'</td><td>'+escapeHtml(x.ip||'—')+'<br><span class="muted">'+escapeHtml(short(x.request_id))+'</span></td></tr>').join(''):'<tr><td colspan="6" class="empty">No audit events yet</td></tr>';
 }catch(e){$('auditRows').innerHTML='<tr><td colspan="6" class="empty">'+escapeHtml(e.message)+'</td></tr>';}
}
$('refreshAudit').addEventListener('click',refreshAudit);
$('verifyAudit').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/audit/verify');msg($('auditStatus'),(r.valid?'Audit trail intact. ':'AUDIT TRAIL INTEGRITY FAILURE. ')+r.entries_checked+' entries · '+r.checkpoints_checked+' signed checkpoints · external checkpoint storage '+r.external_checkpoint_storage.replace('_',' ')+(r.errors.length?'\n'+r.errors.join('\n'):''),r.valid?'success':'error');await refreshAudit();}
 catch(e){msg($('auditStatus'),e.message,'error');}
});
$('checkpointAudit').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/audit/checkpoints',{method:'POST'});msg($('auditStatus'),'Signed checkpoint at entry '+r.seq+' · head '+short(r.entry_hash),'success');await refreshAudit();}
 catch(e){msg($('auditStatus'),e.message,'error');}
});
async function refreshUsers(){
 try{const d=await api('/api/v1/auth/users');const items=d.items||[];
  $('userList').innerHTML=items.length?items.map(u=>'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #203149"><span>'+escapeHtml(u.display_name)+' · '+escapeHtml(u.email)+' · '+escapeHtml(u.role.replaceAll('_',' '))+' · '+(u.is_active?'Active':'Disabled')+' · <span class="tag '+(u.mfa_enabled?'live':'plan')+'">MFA '+(u.mfa_enabled?'ON':'OFF')+'</span></span>'+'<span class="formrow">'+(u.id!==signedInUser.id?'<button class="btn secondary" type="button" data-revoke-user="'+escapeHtml(u.id)+'" data-email="'+escapeHtml(u.email)+'">Revoke sessions</button>':'')+(u.mfa_enabled&&u.id!==signedInUser.id?'<button class="btn secondary" type="button" data-mfa-reset="'+escapeHtml(u.id)+'" data-email="'+escapeHtml(u.email)+'">Reset MFA</button>':'')+'</span></div>').join(''):'No users yet';
  $('userList').querySelectorAll('[data-revoke-user]').forEach(b=>b.addEventListener('click',async()=>{
   if(!confirm('Sign '+b.dataset.email+' out of every device?'))return;
   try{await api('/api/v1/auth/users/'+encodeURIComponent(b.dataset.revokeUser)+'/sessions/revoke',{method:'POST'});msg($('userMessage'),'Sessions revoked for '+b.dataset.email,'success');}catch(e){msg($('userMessage'),e.message,'error');}
  }));
  $('userList').querySelectorAll('[data-mfa-reset]').forEach(b=>b.addEventListener('click',async()=>{
   if(!confirm('Reset MFA for '+b.dataset.email+'? Their sessions will be revoked and they must enroll again.'))return;
   try{await api('/api/v1/auth/users/'+encodeURIComponent(b.dataset.mfaReset)+'/mfa/reset',{method:'POST'});msg($('userMessage'),'MFA reset for '+b.dataset.email,'success');await refreshUsers();}catch(e){msg($('userMessage'),e.message,'error');}
  }));}
 catch(e){msg($('userMessage'),e.message,'error');}
}
$('refreshUsers').addEventListener('click',refreshUsers);
$('userForm').addEventListener('submit',async e=>{
 e.preventDefault();try{const u=await api('/api/v1/auth/users',{method:'POST',body:JSON.stringify({email:$('newUserEmail').value,display_name:$('newUserName').value,password:$('newUserPassword').value,role:$('newUserRole').value})});msg($('userMessage'),'Created '+u.email+' as '+u.role,'success');$('userForm').reset();await refreshUsers();}
 catch(err){msg($('userMessage'),err.message,'error');}
});
// Password recovery
$('forgotLink').addEventListener('click',e=>{e.preventDefault();$('loginForm').classList.add('hidden');$('forgotForm').classList.remove('hidden');$('forgotEmail').value=$('loginEmail').value;});
$('forgotBack').addEventListener('click',()=>{$('forgotForm').classList.add('hidden');showAuth('login');});
$('forgotForm').addEventListener('submit',async e=>{e.preventDefault();
 try{const r=await api('/api/v1/auth/password/recovery/request',{method:'POST',body:JSON.stringify({email:$('forgotEmail').value.trim()})});msg($('loginMessage'),r.message,'success');}
 catch(err){msg($('loginMessage'),err.message,'error');}});
const resetToken=new URLSearchParams(location.search).get('token');
$('resetForm').addEventListener('submit',async e=>{e.preventDefault();
 if($('resetPassword').value!==$('resetPassword2').value){msg($('loginMessage'),'Passwords do not match.','error');return;}
 try{await api('/api/v1/auth/password/recovery/complete',{method:'POST',body:JSON.stringify({token:resetToken,new_password:$('resetPassword').value})});
  history.replaceState(null,'',location.pathname);$('resetForm').reset();$('resetForm').classList.add('hidden');msg($('loginMessage'),'Password updated. Sign in with your new password.','success');showAuth('login');}
 catch(err){msg($('loginMessage'),err.message,'error');}});
if(resetToken){showAuth('none');$('resetForm').classList.remove('hidden');}
else bootAuthenticatedWorkspace();
