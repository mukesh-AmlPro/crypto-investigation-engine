const API_BASE = (window.AMLPRO_API_BASE || '').replace(/\/$/,'');
const $ = id => document.getElementById(id);
let currentNetwork = null;
function csrfToken(){const m=document.cookie.match(/(?:^|;\s*)amlpro_csrf=([^;]+)/);return m?decodeURIComponent(m[1]):'';}
async function apiRaw(path, options={}) {
  const method=(options.method||'GET').toUpperCase();
  const headers={'Accept':'application/json',...(globalThis.workCase?workCase.headers():{}),...(options.headers||{})};
  if(options.body!==undefined && !(options.body instanceof FormData) && !headers['Content-Type']) headers['Content-Type']='application/json';
  if(!['GET','HEAD','OPTIONS'].includes(method)){const t=csrfToken(); if(t) headers['X-CSRF-Token']=t;}
  return fetch(API_BASE + path, {credentials:'same-origin', ...options, method, headers});
}
// Plain-language error messages (launch item L5). The server's own explanation is kept when it gives one.
const FIELD_NAMES={address:'Address',tx_hash:'Transaction hash',network:'Network',email:'Email',password:'Password',code:'Code',limit:'Limit',hops:'Hops'};
function fieldError(x){const loc=(x.loc||[]).filter(p=>p!=='body'&&p!=='query'&&p!=='path');const f=loc.length?(FIELD_NAMES[loc[loc.length-1]]||String(loc[loc.length-1]).replace(/_/g,' ')):'';
 const m=String(x.msg||'is not valid').replace(/^Value error, /,'').replace(/^String should match pattern.*$/,'has an unexpected format').replace(/^String should have at (least|most) (\d+) characters?$/,'should have at $1 $2 characters');
 return f?f+': '+m:m;}
const STATUS_TEXT={400:'The request could not be processed. Check the values and try again.',401:'Your session has ended. Please sign in again.',
 403:'Your account does not have access to this action.',404:'Nothing was found for this request.',409:'This conflicts with existing data. Refresh and try again.',
 413:'The upload or request is too large.',422:'Some of the values are not valid. Check them and try again.',429:'Too many requests in a short time. Wait a minute and try again.',
 500:'Something went wrong on the AMLPro server. Please try again; if it keeps happening, tell your administrator.',
 501:'This capability is not available on this network yet.',502:'The blockchain data source returned an error. Please try again shortly.',
 503:'The blockchain data source is not responding right now. Please try again shortly.',504:'The blockchain data source took too long to answer. Try a smaller request or try again shortly.'};
function errorText(data,status){const d=data&&data.detail;
 if(typeof d==='string'&&/^(internal server error|bad gateway|service unavailable|gateway timeout|not found|too many requests|rate limit exceeded)\.?$/i.test(d.trim())&&STATUS_TEXT[status])return STATUS_TEXT[status];
 if(typeof d==='string'&&d.trim()&&!/^<!doctype|^<html/i.test(d.trim()))return status>=502&&status<=504&&!/source|provider|rpc|network|unavailable|unreachable|timeout|rate/i.test(d)?STATUS_TEXT[status]+' ('+d+')':d;
 if(d&&d.message)return d.message+(d.status?' ('+d.status+')':'');
 if(Array.isArray(d)&&d.length)return d.map(x=>typeof x==='object'?fieldError(x):String(x)).join('; ');
 return (data&&data.message)||STATUS_TEXT[status]||('Unexpected response from the server (HTTP '+status+').');}
// A request that never ends would leave "Loading" on the page for good. Long checks stay well below these limits.
const API_LIMIT_MS = {read: 120000, write: 300000};
// A slow panel can finish after sign-out. Cancel our own reads, and check the
// original account again before using a response or retrying a protected action.
const workspaceReads = new Set();
function cancelWorkspaceReads() {
  for (const controller of workspaceReads) controller.abort();
  workspaceReads.clear();
}
function assertCurrentSession(account) {
  if (account && account !== signedInUser) throw new Error('The session changed. Refresh the workspace to see the current account.');
}
async function api(path, options={}, retried=false) {
  const account = signedInUser;
  if (!account && path.startsWith('/api/v1/') && !path.startsWith('/api/v1/auth/') && !path.startsWith('/api/v1/public/')) {
    throw new Error('Please sign in to load this panel.');
  }
  let response, text, late=false;
  const reads=!options.method||options.method==='GET', stop=typeof AbortController==='function'&&!options.signal?new AbortController():null;
  if (account && reads && stop) workspaceReads.add(stop);
  const timer=stop?setTimeout(()=>{late=true;stop.abort();},reads?API_LIMIT_MS.read:API_LIMIT_MS.write):null;
  try { response = await apiRaw(path, stop?{...options,signal:stop.signal}:options); text = await response.text(); }
  catch (e) { assertCurrentSession(account); const err=new Error(late?(reads?'AMLPro did not answer in time, so nothing was loaded. Try again.':'AMLPro did not answer in time. The action may still have been carried out: reload and check before you repeat it.'):navigator.onLine===false?'You are offline. Check your internet connection and try again.':'Could not reach AMLPro. Check your connection and try again.'); err.status=0; throw err; }
  finally { if (timer) clearTimeout(timer); if (stop) workspaceReads.delete(stop); }
  assertCurrentSession(account);
  let data; try { data = text ? JSON.parse(text) : {}; } catch { data = {detail:text}; }
  if (response.status===403 && data.detail && data.detail.code==='step_up_required' && !retried) {
    const confirmed = await requestStepUp();
    assertCurrentSession(account);
    if (confirmed) return api(path, options, true);
  }
  if (response.status===401 && signedInUser && !path.startsWith('/api/v1/auth/')) leaveWorkspace('expired');
  if (!response.ok) { const err=new Error(errorText(data,response.status)); err.status=response.status; err.detail=data.detail; throw err; }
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
// The type of a contract, read from its code (address index). It never names an owner.
function codeBadge(c){return c&&c.title ? `<span class="badge code-type" title="${escapeHtml([c.meaning,c.shared_funds?'The money of many people is pooled here ('+c.shared_funds+').':'',c.sweeps?'What arrives here is passed on to a fixed parent wallet.':'','Read from the code. Source: '+(c.source||'')+', as of '+(c.as_of||'')+'.'].filter(Boolean).join(' '))}">${escapeHtml(c.title)}</span>` : '';}
function short(v){return v ? String(v).length>20 ? String(v).slice(0,10)+'…'+String(v).slice(-7) : String(v) : '—';}
function csvEscape(v){return '"'+String(v??'').replace(/"/g,'""')+'"';}
function escapeHtml(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
async function addReferenceToCase(type,label,reference,description){
 if(!selectedCaseId){notify('Open a case first (Investigation case management → Open), then add evidence to it.','error');return;}
 try{await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence',{method:'POST',body:JSON.stringify({evidence_type:type,label:label.slice(0,180),reference:String(reference).slice(0,2000),description:(description||'').slice(0,5000)})});
  notify('Added to case '+selectedCaseId+': '+short(reference),'success');await openCase(selectedCaseId);}
 catch(e){notify(e.message,'error');}
}
async function downloadBlob(blob,name,exportKind='general_investigation_export',itemCount=null){
 const mime=(blob.type||'').split(';')[0].toLowerCase(),formats={'application/json':'json','text/csv':'csv','image/png':'png'},format=formats[mime];
 if(!format){notify('This export format cannot be audited, so it was not downloaded.','error');return false;}
 try{
  const bytes=await blob.arrayBuffer(),digest=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
  const contentSha256=Array.from(digest,x=>x.toString(16).padStart(2,'0')).join('');
  await api('/api/v1/audit/client-exports',{method:'POST',body:JSON.stringify({client_event_id:crypto.randomUUID(),
   export_kind:exportKind,format,mime_type:mime,content_sha256:contentSha256,byte_count:blob.size,item_count:itemCount})});
 }catch(err){notify(err.status===402?err.message:'Export was not downloaded because its audit record could not be saved. '+err.message,'error');return false;}
 const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);return true;
}
function download(name,content,type,exportKind='general_investigation_export',itemCount=null){
 return downloadBlob(new Blob([content],{type}),name,exportKind,itemCount);
}
// Authentication bootstraps the workspace after a valid session is confirmed.
let selectedCaseId=null;
function caseDate(v){if(typeof amlproTime!=='undefined'&&amlproTime)return amlproTime.format(v);try{return new Date(v).toLocaleString();}catch{return v||'—';}}
async function refreshCases(){
 try{const data=await api('/api/v1/cases?limit=100');const rows=data.items||[];
 $('caseRows').innerHTML=rows.length?rows.map(x=>'<tr><td>'+escapeHtml(x.id)+'</td><td>'+escapeHtml(x.title)+'<br><span class="muted">'+escapeHtml(short(x.subject_address))+' · '+escapeHtml(x.network)+'</span></td><td>'+escapeHtml(x.priority)+'</td><td>'+escapeHtml(x.status)+'</td><td>'+escapeHtml(x.assigned_to||'—')+'</td><td>'+escapeHtml(caseDate(x.updated_at))+'</td><td><button class="btn secondary" type="button" data-case-id="'+escapeHtml(x.id)+'">Open</button></td></tr>').join(''):'<tr><td colspan="7" class="empty">No cases yet. Create the first investigation case above.</td></tr>';
 $('caseRows').querySelectorAll('[data-case-id]').forEach(b=>b.addEventListener('click',()=>openCase(b.dataset.caseId)));
 }catch(e){$('caseRows').innerHTML='<tr><td colspan="7" class="empty">'+escapeHtml(e.message)+'</td></tr>';}
}
const caseEditorActions=['caseStatus','saveCaseStatus','caseNote','noteAuthor','addCaseNote','evidenceLabel',
 'evidenceType','evidenceRef','evidenceAuthor','addCaseEvidence','evidenceFile','evidenceFileLabel','uploadEvidenceFile','verifyAllEvidence'];
$('selectedCaseMeta').parentElement.insertAdjacentHTML('beforeend',
 '<form id="caseReviewerForm" class="formrow mt hidden"><label for="caseReviewerEmail">Case reviewer</label>'+
 '<input class="field" id="caseReviewerEmail" type="email" maxlength="254">'+
 '<button class="btn secondary" type="submit">Save reviewer</button>'+
 '<button class="btn secondary" id="removeCaseReviewer" type="button">Remove reviewer</button></form>');
async function setCaseReviewer(email){
 const id=selectedCaseId;
 try{
  await api('/api/v1/cases/'+encodeURIComponent(id),{method:'PATCH',body:JSON.stringify({reviewer_email:email})});
  if(selectedCaseId===id){await openCase(id);msg($('caseMessage'),email?'Reviewer saved.':'Reviewer removed.','success');}
 }catch(e){msg($('caseMessage'),e.message,'error');}
}
$('caseReviewerForm').addEventListener('submit',e=>{e.preventDefault();const email=$('caseReviewerEmail').value.trim();if(email)setCaseReviewer(email);});
$('removeCaseReviewer').addEventListener('click',()=>setCaseReviewer(''));
async function openCase(id){
 try{const x=await api('/api/v1/cases/'+encodeURIComponent(id));selectedCaseId=id;globalThis.openCaseRecord=x;$('caseDetail').classList.remove('hidden');$('selectedCaseTitle').textContent=x.title;$('selectedCaseMeta').textContent=x.id+' · '+x.network+' · '+x.subject_address;$('caseStatus').value=x.status;
 if(x.can_edit===false)$('selectedCaseMeta').textContent+=' · Read-only review';
 $('caseReviewerForm').classList.toggle('hidden',signedInUser?.role!=='super_admin');
 $('caseReviewerEmail').value=x.reviewer_email||'';
 $('removeCaseReviewer').disabled=!x.reviewer_email;
 caseEditorActions.forEach(id=>{$(id).disabled=x.can_edit===false;});
 $('caseNotes').textContent=(x.notes||[]).map(n=>caseDate(n.created_at)+' · '+n.author+(n.kind&&n.kind!=='note'?' · '+({fact:'Verified fact',automated:'Automated finding',unverified:'Source-backed but unverified',hypothesis:'Hypothesis',conclusion:'Investigator conclusion'}[n.kind]||n.kind).toUpperCase():'')+'\n'+n.body).join('\n\n')||'No notes yet';
 $('caseEvidence').textContent=(x.evidence||[]).map(v=>v.label+' ['+v.evidence_type+']\n'+v.reference+'\n'+v.description).join('\n\n')||'No evidence references yet';
 renderEvidenceFiles(x.evidence_files||[]);
 if(x.can_edit===false)$('evidenceFiles').querySelectorAll('[data-verify]').forEach(button=>button.disabled=true);
 $('caseEvents').textContent=(x.events||[]).map(v=>caseDate(v.created_at)+' · '+v.event_type+' · '+v.actor+' · '+JSON.stringify(v.details)).join('\n')||'No events yet';
 }catch(e){msg($('caseMessage'),e.message,'error');}
}
function fmtBytes(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';}
function canDeleteEvidenceFile(file,user=signedInUser,now=Date.now()){
 if(user?.role!=='super_admin'||!file?.available||file.deleted_at||file.legal_hold)return false;
 const deadline=Date.parse(file.retention_until||'');
 return Number.isFinite(deadline)&&deadline<=now;
}
function evidenceDeletionError(error){
 if(error?.status===410)return 'This evidence file is already deleted.';
 if(error?.status!==409)return 'Evidence deletion could not be completed. Check your access and refresh the case.';
 const detail=String(error.message||'');
 if(detail==='Evidence file is under legal hold')return 'Deletion is blocked by the active legal hold.';
const retained=detail.match(/^Evidence is retained until (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))$/);
 if(retained&&Number.isFinite(Date.parse(retained[1])))return 'Deletion is blocked by the retention period until '+retained[1]+'.';
 return 'Deletion is blocked by a server-side retention or legal-hold rule. Refresh the case and try again only if authorized.';
}
function renderEvidenceFiles(files){
 if(!files.length){$('evidenceFiles').textContent='No evidence files yet';return;}
 const now=Date.now();
 // The list is drawn again after every download and check. Whoever works with the keyboard keeps the place, and an opened custody record stays open.
 const box=$('evidenceFiles'),held=box.contains?.(document.activeElement)?document.activeElement:null;
 const place=held?[...held.attributes].filter(a=>a.name.startsWith('data-')).map(a=>'['+a.name+'="'+CSS.escape(a.value)+'"]').join(''):'';
 const opened=[...(box.querySelectorAll?.('[data-custody-panel]')||[])].filter(p=>!p.hidden).map(p=>[p.dataset.custodyPanel,p.innerHTML]);
 $('evidenceFiles').innerHTML=files.map(f=>{
  const deadline=Date.parse(f.retention_until||'');
  const retention=Number.isFinite(deadline)?'Retention deadline: '+escapeHtml(caseDate(f.retention_until)):'Retention deadline unavailable';
  const deletionState=f.legal_hold?'Deletion blocked: legal hold is active.':
   !Number.isFinite(deadline)?'Deletion unavailable: retention deadline is missing or invalid.':
   deadline>now?'Retained until '+escapeHtml(caseDate(f.retention_until))+'.':
   'Retention deadline elapsed; server authorization is still required.';
  const deleteAction=canDeleteEvidenceFile(f)?'<button class="btn secondary" type="button" data-delete-evidence="'+escapeHtml(f.id)+'" aria-label="Permanently delete encrypted evidence file">Delete encrypted file</button>':'';
  return '<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:center;padding:6px 0;border-bottom:1px solid #33281a"><div><strong>'+escapeHtml(f.original_filename)+'</strong> · '+fmtBytes(f.size_bytes)+' · <span class="tag '+(f.scan_status==='clean'?'live':'plan')+'">'+escapeHtml((f.scan_status||'not_scanned').replace('_',' '))+'</span>'+(f.legal_hold?' · <span class="tag plan">LEGAL HOLD</span>':'')+'<br><span class="muted" style="font-size:11px">'+retention+'<br>'+escapeHtml(f.uploaded_by)+' · '+escapeHtml(caseDate(f.uploaded_at))+' · last check: '+escapeHtml(f.last_verification_result||'—')+'</span><br><span role="status">'+deletionState+'</span></div><div class="formrow">'+(f.available?'<button class="btn secondary" type="button" data-dl="'+escapeHtml(f.id)+'" data-name="'+escapeHtml(f.original_filename)+'" aria-label="Download '+escapeHtml(f.original_filename)+'">Download</button><button class="btn secondary" type="button" data-verify="'+escapeHtml(f.id)+'" aria-label="Verify '+escapeHtml(f.original_filename)+'">Verify</button>'+(/\.(txt|json|csv|tsv|md|log)$/i.test(f.original_filename)?'<button class="btn secondary" type="button" data-ev-text="'+escapeHtml(f.id)+'" data-ev-name="'+escapeHtml(f.original_filename)+'">Find wallets and sites</button>':/\.(png|jpe?g|gif|webp)$/i.test(f.original_filename)?'<button class="btn secondary" type="button" data-ev-media="'+escapeHtml(f.id)+'">Picture details</button>'+(/gif$/i.test(f.original_filename)?'':'<button class="btn secondary" type="button" data-pic-read="'+escapeHtml(f.id)+'">Read text in this picture</button>'):''):'<span class="tag">Deleted</span>')+'<button class="btn secondary" type="button" data-custody="'+escapeHtml(f.id)+'" aria-label="Show chain of custody for this evidence file">Custody</button>'+deleteAction+'</div><div data-custody-panel="'+escapeHtml(f.id)+'" style="flex-basis:100%" hidden></div><div data-ev-out="'+escapeHtml(f.id)+'" style="flex-basis:100%;min-width:0" aria-live="polite"></div></div>';
 }).join('');
 $('evidenceFiles').querySelectorAll('[data-dl]').forEach(b=>b.addEventListener('click',()=>downloadEvidence(b.dataset.dl,b.dataset.name)));
 $('evidenceFiles').querySelectorAll('[data-verify]').forEach(b=>b.addEventListener('click',()=>verifyEvidence(b.dataset.verify)));
 $('evidenceFiles').querySelectorAll('[data-delete-evidence]').forEach(b=>b.addEventListener('click',()=>deleteEvidenceFile(b.dataset.deleteEvidence)));
 $('evidenceFiles').querySelectorAll('[data-custody]').forEach(b=>b.addEventListener('click',()=>showEvidenceCustody(b.dataset.custody)));
 for(const [id,text] of opened){const p=box.querySelector('[data-custody-panel="'+CSS.escape(id)+'"]');if(p){p.innerHTML=text;p.hidden=false;}}
 // Other scripts add their buttons a moment later, so a place that is not there yet is looked for once more.
 const back=()=>{const el=place&&box.querySelector(place);if(el)el.focus({preventScroll:true});return !!el;};
 if(place&&!back())setTimeout(()=>{if(document.activeElement===document.body)back();},0);
}
function renderCustody(r){
 const events=Array.isArray(r?.events)?r.events:[];
 const rows=events.length?events.map(e=>'<li><strong>'+escapeHtml(e.label)+'</strong> · '+escapeHtml(e.actor_email||'unknown')+(e.actor_role?' ('+escapeHtml(e.actor_role)+')':'')+' · '+escapeHtml(caseDate(e.at))+(e.outcome&&e.outcome!=='success'?' · <span class="tag plan">'+escapeHtml(e.outcome)+'</span>':'')+'<br><span class="muted" style="font-size:11px">Audit hash '+escapeHtml(String(e.audit_entry_hash||'').slice(0,16))+'…</span></li>').join(''):'<li>No custody events recorded for this file.</li>';
 const more=r?.truncated?'<p class="muted">Showing the first '+escapeHtml(String(r.limit))+' events only.</p>':'';
 const limits=(Array.isArray(r?.limitations)?r.limitations:[]).map(x=>'<li>'+escapeHtml(x)+'</li>').join('');
 return '<div style="padding:6px 0 10px"><p class="muted" style="font-size:11px">Chain of custody from the '+escapeHtml(r?.source||'audit log')+' · SHA-256 '+escapeHtml(r?.file?.sha256||'')+'</p><ol>'+rows+'</ol>'+more+(limits?'<ul class="muted" style="font-size:11px">'+limits+'</ul>':'')+'</div>';
}
async function showEvidenceCustody(fileId){
 const panel=$('evidenceFiles').querySelector('[data-custody-panel="'+CSS.escape(fileId)+'"]');
 if(!panel)return;
 if(!panel.hidden){panel.hidden=true;return;}
 try{const r=await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence/files/'+encodeURIComponent(fileId)+'/custody');
  const now=$('evidenceFiles').querySelector('[data-custody-panel="'+CSS.escape(fileId)+'"]')||panel;   // the list may have been drawn again meanwhile
  now.innerHTML=renderCustody(r);now.hidden=false;
 }catch(e){msg($('caseMessage'),e.message,'error');}
}
async function deleteEvidenceFile(fileId){
 const caseId=selectedCaseId;
 if(!caseId||signedInUser?.role!=='super_admin')return;
 if(!confirm('Permanently delete this encrypted evidence file? The server retains its evidence metadata and integrity hash. This action cannot be undone.'))return;
 try{
  await api('/api/v1/cases/'+encodeURIComponent(caseId)+'/evidence/files/'+encodeURIComponent(fileId),{method:'DELETE'});
  if(selectedCaseId===caseId)await openCase(caseId);
  msg($('caseMessage'),'Encrypted evidence file deleted; its metadata and integrity hash remain in the case record.','success');
 }catch(e){msg($('caseMessage'),evidenceDeletionError(e),'error');}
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
  const summary=v.intact?'Integrity verified: stored file matches recorded SHA-256.':
   v.intact===null?'Evidence file is unavailable for verification: '+v.status:'Integrity failure: '+v.status;
  msg($('caseMessage'),summary,v.intact?'success':'error');await openCase(selectedCaseId);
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
 try{
  const r=await api('/api/v1/cases/'+encodeURIComponent(selectedCaseId)+'/evidence/verify',{method:'POST'});
  const details=[r.files_checked+' file record(s) checked'];
  if(r.all_intact)details.push('all intact');
  if(r.failures)details.push(r.failures+' integrity failure(s)');
  if(r.unavailable)details.push(r.unavailable+' unavailable for verification');
  msg($('caseMessage'),r.files_checked?details.join(' · '):'No evidence files to verify.',r.all_intact?'success':r.files_checked?'error':'');
  await openCase(selectedCaseId);
 }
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
function hideWorkspace() {
 signedInUser=null;
 pendingMfaToken=null;
 cancelWorkspaceReads();
 closeStepUp(false);
 $('appShell').classList.add('hidden');
 document.dispatchEvent(new Event('amlpro:workspace-hidden'));
 for (const key of ['amlpro_tabs','amlpro_work_case','amlpro_pending_search']) {
  try { sessionStorage.removeItem(key); } catch {}
 }
}
function leaveWorkspace(reason) {
 if (signedInUser) hideWorkspace();
 // A new document discards private drafts, open cases and in-memory graph data.
 // Only a fixed notice code survives. Never reuse a case URL for another login.
 try { sessionStorage.setItem('amlpro_logout_notice',reason); } catch {}
 location.replace(location.pathname+'?signed-out=1');
}
function signedOutScreen() {
 history.replaceState(null,'',location.pathname);
 showAuth('login');
 let notice;
 try {
  notice=sessionStorage.getItem('amlpro_logout_notice');
  sessionStorage.removeItem('amlpro_logout_notice');
 } catch {}
 if (notice==='password') msg($('loginMessage'),'Password changed. All sessions were signed out. Sign in with your new password.','success');
 else if (notice==='expired') msg($('loginMessage'),'Your session ended. Please sign in again.','error');
 else if (notice!=='confirmed') msg($('loginMessage'),'Sign-out could not be confirmed. Close this browser and check your sessions when reconnected.','error');
}
function showAuth(mode){
 if (!signedInUser) cancelWorkspaceReads();
 document.dispatchEvent(new Event('amlpro:workspace-hidden'));
 document.documentElement?.classList.remove('opening');
 $('appShell').classList.add('hidden');$('authScreen').classList.remove('hidden');
 $('loginForm').classList.toggle('hidden',mode!=='login');$('codeForm').classList.add('hidden');$('codeLinkRow').classList.toggle('hidden',mode!=='login'||!signInOptions.email_code);$('mfaForm').classList.toggle('hidden',mode!=='mfa');$('forgotForm').classList.add('hidden');if(mode!=='none')$('resetForm').classList.add('hidden');$('enrollPanel').classList.toggle('hidden',mode!=='enroll');
 if(mode==='enroll'){$('loginMessage').classList.add('hidden');['enrollStep2','enrollStep3'].forEach(id=>$(id).classList.add('hidden'));$('enrollStep1').classList.remove('hidden');$('enrollPassword').value='';$('enrollCode').value='';$('enrollCancel').classList.toggle('hidden',!enrollReturnsToApp);
  $('enrollIntro').textContent=enrollReturnsToApp?'Add a second factor to your account. You will need it at every sign-in.':'Your role requires multi-factor authentication. Set it up now to continue.';}
 if(mode==='mfa')$('mfaCode').focus();
}
function renderEnrollQr(uri){
 const box=$('enrollQr');if(!box)return;box.innerHTML='';
 try{if(typeof qrcode!=='function')throw new Error('QR library missing');const qr=qrcode(0,'M');qr.addData(uri);qr.make();
  box.innerHTML=qr.createSvgTag({cellSize:5,margin:2,scalable:false});box.classList.remove('hidden');}
 catch(e){box.classList.add('hidden');}
}
// Only the server's own answer decides whether to show the sign-in page. A slow or failed panel must not look like a sign-out.
async function readSession(){
 try{return await api('/api/v1/auth/me');}
 catch(e){if(e.status&&e.status<500)throw e;await new Promise(done=>setTimeout(done,1500));return api('/api/v1/auth/me');}
}
// The other scripts add their parts at DOMContentLoaded. Shown before that, the page was built under the reader's eyes and jumped several times.
const pageAssembled=['loading','interactive'].includes(document.readyState)?new Promise(done=>document.addEventListener('DOMContentLoaded',()=>setTimeout(done,0))):Promise.resolve();
async function bootAuthenticatedWorkspace(){
 let data;
 try{data=await readSession();}
 catch(e){showAuth('login');if(!e.status||e.status>=500)msg($('loginMessage'),e.message,'error');return;}
 try{
  $('planUsage').textContent='Loading your monthly usage…';
  if(data.mfa_enrollment_required){signedInUser=null;enrollReturnsToApp=false;showAuth('enroll');return;}
  await pageAssembled;
  // A session pending enrollment cannot open protected panels.
  signedInUser=data.user;
  document.documentElement?.classList.remove('opening');$('authScreen').classList.add('hidden');$('appShell').classList.remove('hidden');
  $('currentUser').textContent=signedInUser.display_name+' · '+(signedInUser.role_label||signedInUser.role.replaceAll('_',' '))+
   (signedInUser.email_verified_at?' · Email verified':'');$('currentUser').title=$('currentUser').textContent;
  if(signedInUser.must_change_password)msg($('toast'),'Your password was reset by the Super Admin. Choose a new password under Security → Change password.','error');
  $('noteAuthor').value=signedInUser.email;$('evidenceAuthor').value=signedInUser.email;
  $('noteAuthor').readOnly=true;$('evidenceAuthor').readOnly=true;
  $('planUsage').onclick=event=>{if(event.target.closest('#planUsageRefresh'))refreshEntitlements();};
  const isAdmin=signedInUser.role==='super_admin';
  $('userAdminCard').style.display=isAdmin?'block':'none';$('auditAdminCard').style.display=isAdmin?'block':'none';
  document.dispatchEvent(new Event('amlpro:workspace-ready'));
  const panels=[initIntel,refreshCases,refreshMfaStatus,refreshSessions,refreshEntitlements,...(isAdmin?[refreshUsers,refreshAudit]:[])];
  const loaded=await Promise.allSettled(panels.map(async load=>load()));
  if(signedInUser&&loaded.some(r=>r.status==='rejected'))msg($('toast'),'Part of the workspace could not be loaded. You are still signed in; refresh the page to try again.','error');
 }catch(e){if(signedInUser)msg($('toast'),'The workspace did not load completely. You are still signed in; refresh the page to try again.','error');}
}
$('loginForm').addEventListener('submit',async e=>{
 e.preventDefault();$('loginButton').disabled=true;$('loginButton').textContent='Signing in…';
 try{const r=await api('/api/v1/auth/login',{method:'POST',body:JSON.stringify({email:$('loginEmail').value,password:$('loginPassword').value})});$('loginPassword').value='';
  if(r.mfa_required){pendingMfaToken=r.mfa_token;$('mfaCode').value='';msg($('loginMessage'),'Password accepted. Second factor required.','success');showAuth('mfa');return;}
  msg($('loginMessage'),'Signed in successfully. Loading workspace…','success');await bootAuthenticatedWorkspace();showSignInAlert(r.sign_in_alert);}
 catch(err){msg($('loginMessage'),err.message,'error');}
 finally{$('loginButton').disabled=false;$('loginButton').textContent='Sign in securely';}
});
$('mfaForm').addEventListener('submit',async e=>{
 e.preventDefault();$('mfaButton').disabled=true;
 try{const r=await api('/api/v1/auth/mfa/verify',{method:'POST',body:JSON.stringify({mfa_token:pendingMfaToken,code:$('mfaCode').value.trim()})});pendingMfaToken=null;
  msg($('loginMessage'),'Verified.'+(r.recovery_codes_remaining<=3?' Only '+r.recovery_codes_remaining+' recovery codes left — generate new ones in Account security.':''),r.recovery_codes_remaining<=3?'error':'success');await bootAuthenticatedWorkspace();showSignInAlert(r.sign_in_alert);}
 catch(err){msg($('loginMessage'),err.message,'error');if(err.status===429||/expired/i.test(err.message)){pendingMfaToken=null;showAuth('login');}}
 finally{$('mfaButton').disabled=false;$('mfaCode').value='';}
});
$('mfaCancel').addEventListener('click',()=>{pendingMfaToken=null;$('loginMessage').classList.add('hidden');showAuth('login');});
$('enrollStart').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/auth/mfa/enroll/start',{method:'POST',body:JSON.stringify({password:$('enrollPassword').value})});$('enrollPassword').value='';
  $('enrollSecret').textContent=r.secret.replace(/(.{4})/g,'$1 ').trim();$('enrollUri').textContent=r.otpauth_uri;renderEnrollQr(r.otpauth_uri);$('enrollStep1').classList.add('hidden');$('enrollStep2').classList.remove('hidden');$('enrollCode').focus();}
 catch(e){msg($('loginMessage'),e.message,'error');}
});
$('enrollConfirm').addEventListener('click',async()=>{
 try{const r=await api('/api/v1/auth/mfa/enroll/confirm',{method:'POST',body:JSON.stringify({code:$('enrollCode').value.trim()})});
  $('recoveryCodes').textContent=r.recovery_codes.join('\n');$('enrollStep2').classList.add('hidden');$('enrollStep3').classList.remove('hidden');$('enrollCancel').classList.add('hidden');$('loginMessage').classList.add('hidden');}
 catch(e){msg($('loginMessage'),e.message,'error');}
});
$('enrollDone').addEventListener('click',async()=>{$('recoveryCodes').textContent='';await bootAuthenticatedWorkspace();});
$('enrollCancel').addEventListener('click',async()=>{await bootAuthenticatedWorkspace();});
$('logoutButton').addEventListener('click',async()=>{
 $('logoutButton').disabled=true;
 hideWorkspace();
 try { await api('/api/v1/auth/logout',{method:'POST'}); }
 catch { leaveWorkspace('unconfirmed'); return; }
 leaveWorkspace('confirmed');
});
// Owner decision 2026-12-19: downloads need the Pro plan. The server enforces it; this only labels the buttons so
// Free users know before they click.
const DOWNLOAD_BUTTONS=['wPdf','wCsv','wJson','hdDownload','snJson','scCsv','scTxCsv','fcPng','fcCsv','fcPdf','fcJson','gPng','gJson','crPdf','crJson','crHtml'];
function markDownloadButtons(allowed){
 DOWNLOAD_BUTTONS.forEach(id=>{const b=document.getElementById(id);if(!b)return;
  if(b.dataset.origTitle===undefined)b.dataset.origTitle=b.title||'';
  b.dataset.proOnly=allowed?'':'1';b.title=allowed?b.dataset.origTitle:'Pro plan: downloads are not included in Free access';
  let tag=b.querySelector('.pro-tag');if(!allowed&&!tag){tag=document.createElement('span');tag.className='pro-tag';tag.textContent=' · Pro';b.append(tag);}
  if(allowed&&tag)tag.remove();});
}
function monthlyValueStatement({period,usage}){
 const wallets=usage.wallet_searches.used, transactions=usage.transaction_searches.used;
 if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(period) ||
    ![wallets,transactions,wallets+transactions].every(n=>Number.isSafeInteger(n)&&n>=0)){
  return '<p class="hint">Monthly customer value statement unavailable.</p>';
 }
 const total=wallets+transactions;
 return '<h3>Monthly customer value statement</h3>'+
  '<p>'+escapeHtml(period)+' UTC, month to date · Your recorded searches: <strong>'+total+'</strong>'+
  ' ('+wallets+' wallet, '+transactions+' transaction).</p>'+
  '<p class="hint">Repeated searches count separately. Pending searches are excluded. These counts do not measure funds recovered or losses prevented.</p>';
}
async function refreshEntitlements(){
 const account=signedInUser;
 try{
  const d=await api('/api/v1/entitlements/me');
  if(!account || account!==signedInUser)return;
  const metrics=[['Wallet searches',d.usage.wallet_searches],['Transaction searches',d.usage.transaction_searches]];
  $('planUsage').innerHTML='<div class="sectionhead"><div><h2>Plan and monthly usage</h2><small>'+escapeHtml(d.plan.toUpperCase())+' · UTC period '+escapeHtml(d.period)+'</small></div><button class="btn secondary" id="planUsageRefresh" type="button">Refresh usage</button><span class="tag live">'+(d.plan==='free'?'Free access':'Administrator-assigned plan')+'</span></div>'+
   metrics.map(([name,v])=>{const percent=v.unlimited?0:v.limit?Math.min(100,((v.used+v.reserved)/v.limit)*100):0;return '<div style="margin:10px 0"><div class="formrow" style="justify-content:space-between"><strong>'+name+'</strong><span class="muted">'+v.used+' used · '+(v.unlimited?'no limit':v.remaining+' remaining / '+v.limit)+'</span></div><div style="height:7px;background:#33281a;border-radius:8px;overflow:hidden"><div style="height:100%;width:'+percent+'%;background:var(--cyan)"></div></div>'+(v.reserved?'<small class="muted">'+v.reserved+' in progress</small>':'')+'</div>';}).join('')+
   monthlyValueStatement(d)+
   '<p class="hint">'+escapeHtml(d.message)+' Usage resets on the first day of each UTC month.</p>'+
   (d.plan==='pro'&&!d.unlimited?'<p class="notice">To cancel Pro, ask your administrator to switch you to Free. Export any needed case reports as PDF or JSON first. Your cases stay in place, but downloads and reports stop immediately when the plan changes.</p>':'')+
   (d.capabilities&&!d.capabilities.downloads_and_reports?'<p class="notice">Downloads and reports (PDF, CSV, Excel, JSON) are part of the Pro plan. You can search and view every result on screen.</p>':'');
  markDownloadButtons(!d.capabilities||d.capabilities.downloads_and_reports);
 }catch(e){if(account && account===signedInUser)$('planUsage').innerHTML='<div class="message error">'+escapeHtml(e.message)+'</div><button class="btn secondary" id="planUsageRefresh" type="button">Retry usage</button>';}
}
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
 const pm=$('passwordMessage');msg(pm,'Changing password…','');
 try{await api('/api/v1/auth/password/change',{method:'POST',body:JSON.stringify({current_password:$('currentPassword').value,new_password:$('newPassword').value})});
  $('passwordForm').reset();pm.classList.add('hidden');leaveWorkspace('password');}
 catch(err){msg(pm,err.message,'error');pm.scrollIntoView({block:'nearest'});}
});
// S1.13.01: unusual sign-in signals. Explanations come from the server; every value is escaped.
function renderSignInAlert(lines){
 if(!Array.isArray(lines)||!lines.length)return '';
 return '<b>Unusual sign-in noticed on your account.</b><ul>'+lines.map(l=>'<li>'+escapeHtml(l)+'</li>').join('')+
  '</ul><small>If this was you, nothing needs doing. If not, open Account security, revoke other sessions and change your password.</small>';
}
function renderSecurityEvents(items){
 const rows=Array.isArray(items)?items:[];
 if(!rows.length)return '<p class="hint">No unusual sign-ins recorded in the last 90 days.</p>';
 return rows.map(x=>'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #33281a"><span>'+
  escapeHtml(caseDate(x.created_at))+' · '+escapeHtml(x.device||'unknown device')+' · network '+escapeHtml(x.network||'unknown')+
  '<br><span class="muted" style="font-size:11px">'+(x.explanations||[]).map(escapeHtml).join('; ')+'</span></span>'+
  (x.acknowledged_at?'<span class="tag">Reviewed</span>':'<button class="btn secondary" type="button" data-security-event="'+escapeHtml(x.id)+'">This was me</button>')+'</div>').join('');
}
function showSignInAlert(lines){
 const html=renderSignInAlert(lines);if(!html)return;
 let box=$('signInAlert');
 if(!box){box=document.createElement('div');box.id='signInAlert';box.className='notice';box.setAttribute('role','alert');
  const main=document.querySelector('.main');if(!main)return;main.insertBefore(box,main.firstChild);}
 box.innerHTML=html;
}
async function refreshSecurityEvents(){
 let box=$('securityEvents');
 if(!box){const list=$('sessionList');if(!list)return;box=document.createElement('div');box.id='securityEvents';box.setAttribute('aria-label','Recent unusual sign-ins');
  const h=document.createElement('h3');h.textContent='Recent unusual sign-ins';h.style.fontSize='13px';list.after(h);h.after(box);}
 try{const d=await api('/api/v1/auth/security-events');box.innerHTML=renderSecurityEvents(d.items);
  box.querySelectorAll('[data-security-event]').forEach(b=>b.addEventListener('click',async()=>{try{await api('/api/v1/auth/security-events/'+encodeURIComponent(b.dataset.securityEvent)+'/acknowledge',{method:'POST'});await refreshSecurityEvents();}catch(e){msg($('securityMessage'),e.message,'error');}}));
 }catch(e){box.textContent=e.message;}
}
async function refreshSessions(){
 refreshSecurityEvents();
 try{const d=await api('/api/v1/auth/sessions');const items=d.items||[];
  $('sessionPolicy').textContent=d.idle_timeout_minutes>0?'Sessions end after '+d.idle_timeout_minutes+' minutes of inactivity':'Idle timeout disabled';
  $('sessionList').innerHTML=items.map(x=>'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #33281a"><span>'+(x.current?'<span class="tag live">This device</span> ':'')+escapeHtml(x.ip||'unknown IP')+' · '+escapeHtml(short(x.user_agent)||'unknown client')+'<br><span class="muted" style="font-size:11px">Signed in '+escapeHtml(caseDate(x.created_at))+' · last active '+escapeHtml(caseDate(x.last_seen_at||x.created_at))+(x.mfa_method?' · '+escapeHtml(x.mfa_method):'')+'</span></span>'+(x.current?'':'<button class="btn secondary" type="button" data-session="'+escapeHtml(x.id)+'">Revoke</button>')+'</div>').join('')||'No active sessions';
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
  $('userList').innerHTML=items.length?items.map(u=>'<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #33281a"><span>'+escapeHtml(u.display_name)+' · '+escapeHtml(u.email)+' · '+escapeHtml(u.role_label||u.role.replaceAll('_',' '))+' · '+(u.is_active?'Active':'Disabled')+' · <span class="tag '+(u.mfa_enabled?'live':'plan')+'">MFA '+(u.mfa_enabled?'ON':'OFF')+'</span></span>'+'<span class="formrow">'+(u.id!==signedInUser.id?'<button class="btn secondary" type="button" data-revoke-user="'+escapeHtml(u.id)+'" data-email="'+escapeHtml(u.email)+'">Revoke sessions</button>':'')+(u.mfa_enabled&&u.id!==signedInUser.id?'<button class="btn secondary" type="button" data-mfa-reset="'+escapeHtml(u.id)+'" data-email="'+escapeHtml(u.email)+'">Reset MFA</button>':'')+(u.role!=='super_admin'?'<button class="btn secondary" type="button" data-temp-password="'+escapeHtml(u.id)+'" data-email="'+escapeHtml(u.email)+'">Temporary password</button>':'')+(u.must_change_password?' <span class="tag plan">Must change password</span>':'')+'</span></div>').join(''):'No users yet';
  $('userList').querySelectorAll('[data-revoke-user]').forEach(b=>b.addEventListener('click',async()=>{
   if(!confirm('Sign '+b.dataset.email+' out of every device?'))return;
   try{await api('/api/v1/auth/users/'+encodeURIComponent(b.dataset.revokeUser)+'/sessions/revoke',{method:'POST'});msg($('userMessage'),'Sessions revoked for '+b.dataset.email,'success');}catch(e){msg($('userMessage'),e.message,'error');}
  }));
  $('userList').querySelectorAll('[data-temp-password]').forEach(b=>b.addEventListener('click',async()=>{
   const temporary=prompt('Temporary password for '+b.dataset.email+' (12+ characters with upper, lower case and a digit). Share it privately; they must change it after signing in.');
   if(!temporary)return;
   try{await api('/api/v1/auth/users/'+encodeURIComponent(b.dataset.tempPassword)+'/password/reset',{method:'POST',body:JSON.stringify({temporary_password:temporary})});msg($('userMessage'),'Temporary password set for '+b.dataset.email+'. They were signed out everywhere.','success');await refreshUsers();}catch(e){msg($('userMessage'),e.message,'error');}
  }));
  $('userList').querySelectorAll('[data-mfa-reset]').forEach(b=>b.addEventListener('click',async()=>{
   if(!confirm('Reset MFA for '+b.dataset.email+'? Their sessions will be revoked and they must enroll again.'))return;
   try{await api('/api/v1/auth/users/'+encodeURIComponent(b.dataset.mfaReset)+'/mfa/reset',{method:'POST'});msg($('userMessage'),'MFA reset for '+b.dataset.email,'success');await refreshUsers();}catch(e){msg($('userMessage'),e.message,'error');}
  }));}
 catch(e){msg($('userMessage'),e.message,'error');}
}
$('refreshUsers').addEventListener('click',refreshUsers);
$('userForm').addEventListener('submit',async e=>{
 e.preventDefault();try{const u=await api('/api/v1/auth/users',{method:'POST',body:JSON.stringify({email:$('newUserEmail').value,display_name:$('newUserName').value,password:$('newUserPassword').value,role:$('newUserRole').value})});msg($('userMessage'),'Created '+u.email+' as '+(u.role_label||u.role),'success');$('userForm').reset();await refreshUsers();}
 catch(err){msg($('userMessage'),err.message,'error');}
});
// Sign-in with an emailed one-time code (offered only when the server can send email)
var signInOptions={};
api('/api/v1/auth/options').then(o=>{signInOptions=o||{};$('codeLinkRow').classList.toggle('hidden',!signInOptions.email_code||$('loginForm').classList.contains('hidden'));}).catch(()=>{});
$('codeLink').addEventListener('click',e=>{e.preventDefault();$('loginForm').classList.add('hidden');$('codeLinkRow').classList.add('hidden');$('codeForm').classList.remove('hidden');
 $('codeEmail').value=$('loginEmail').value;['codeValueLabel','codeValue','codeVerify'].forEach(id=>$(id).classList.add('hidden'));$('codeEmail').focus();});
$('codeBack').addEventListener('click',()=>{$('loginMessage').classList.add('hidden');showAuth('login');});
$('codeSend').addEventListener('click',async()=>{
 if(!$('codeEmail').reportValidity())return;$('codeSend').disabled=true;
 try{const r=await api('/api/v1/auth/login/code/request',{method:'POST',body:JSON.stringify({email:$('codeEmail').value.trim()})});
  msg($('loginMessage'),r.message,r.status==='unavailable'?'error':'success');
  if(r.status!=='unavailable'){['codeValueLabel','codeValue','codeVerify'].forEach(id=>$(id).classList.remove('hidden'));$('codeSend').textContent='Send a new code';$('codeValue').focus();}}
 catch(err){msg($('loginMessage'),err.message,'error');}
 finally{$('codeSend').disabled=false;}});
$('codeForm').addEventListener('submit',async e=>{e.preventDefault();$('codeVerify').disabled=true;
 try{const r=await api('/api/v1/auth/login/code/verify',{method:'POST',body:JSON.stringify({email:$('codeEmail').value.trim(),code:$('codeValue').value.trim()})});$('codeValue').value='';
  if(r.mfa_required){pendingMfaToken=r.mfa_token;$('mfaCode').value='';msg($('loginMessage'),'Code accepted. Second factor required.','success');showAuth('mfa');return;}
  msg($('loginMessage'),'Signed in successfully. Loading workspace…','success');await bootAuthenticatedWorkspace();}
 catch(err){msg($('loginMessage'),err.message,'error');}
 finally{$('codeVerify').disabled=false;}});
// Password recovery
$('forgotLink').addEventListener('click',e=>{e.preventDefault();$('loginForm').classList.add('hidden');$('forgotForm').classList.remove('hidden');$('forgotEmail').value=$('loginEmail').value;});
$('forgotBack').addEventListener('click',()=>{$('forgotForm').classList.add('hidden');showAuth('login');});
$('forgotForm').addEventListener('submit',async e=>{e.preventDefault();
 try{const r=await api('/api/v1/auth/password/recovery/request',{method:'POST',body:JSON.stringify({email:$('forgotEmail').value.trim()})});msg($('loginMessage'),r.message,r.status==='unavailable'?'error':'success');}
 catch(err){msg($('loginMessage'),err.message,'error');}});
const resetToken=new URLSearchParams(location.search).get('token');
$('resetForm').addEventListener('submit',async e=>{e.preventDefault();
 if($('resetPassword').value!==$('resetPassword2').value){msg($('loginMessage'),'Passwords do not match.','error');return;}
 try{await api('/api/v1/auth/password/recovery/complete',{method:'POST',body:JSON.stringify({token:resetToken,new_password:$('resetPassword').value})});
  history.replaceState(null,'',location.pathname);$('resetForm').reset();$('resetForm').classList.add('hidden');msg($('loginMessage'),'Password updated. Sign in with your new password.','success');showAuth('login');}
 catch(err){msg($('loginMessage'),err.message,'error');}});
if(resetToken){showAuth('none');$('resetForm').classList.remove('hidden');}
else if(new URLSearchParams(location.search).get('signed-out')==='1') signedOutScreen();
else bootAuthenticatedWorkspace();

// Load the static, provenance-checked incident examples panel for Explorer.
const incidentExamplesScript = document.createElement('script');
incidentExamplesScript.src = 'incident-examples.js';
incidentExamplesScript.async = true;
document.head.appendChild(incidentExamplesScript);
// S1.18.03: a copy of the person's own records; the server asks for the password or code again first.
$('accountExport')?.addEventListener('click',async()=>{const b=$('accountExport');b.disabled=true;
 try{const d=await api('/api/v1/account/export');download('amlpro-my-account.json',JSON.stringify(d,null,2),'application/json');notify('Your account data was downloaded.','success');}
 catch(err){notify(err.message,'error');}finally{b.disabled=false;}});
