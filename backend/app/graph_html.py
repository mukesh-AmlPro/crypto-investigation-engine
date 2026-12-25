"""A saved investigation's graph as one HTML file that works without AMLPro or the internet (roadmap S3.19.04).

The data stands in the page as JSON text with its SHA-256; the page's own script draws it, with search, filters, notes and a replay by time.
The script is fixed and never built from case data: the policy of the page allows only that script by its hash, no request and no other file.
Case text reaches the page as text only (textContent), so a name with markup in it stays a name.
"""
import base64
import hashlib
import json
from html import escape

NOTES = (
    "Shown is what was in the saved graph. Transfers and addresses that were not loaded when it was saved are missing here too.",
    "A transfer shows a movement between addresses. It does not show who owns or controls them.",
    "Notes and names were written by the investigator or come from the source named beside them.",
    "The SHA-256 is of the data in this file. Compare it with the one that AMLPro recorded in its audit log when the file was made; a changed file could also show a changed hash.")
STYLE = """
:root{color-scheme:light dark;--bg:#fbfaf7;--card:#fff;--text:#1d1a15;--muted:#5f584b;--line:#ddd6c8;--accent:#8a4b0f;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#14120e;--card:#1d1a15;--text:#f2ece0;--muted:#b9ae9a;--line:#3a3428;--accent:#f0b45c;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}main{max-width:1300px;margin:0 auto;padding:16px}h1{font-size:22px;margin:0 0 6px;overflow-wrap:anywhere}h2{font-size:17px;margin:18px 0 6px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin:10px 0}.bar label{display:grid;gap:3px;font-size:13px;color:var(--muted);min-width:0}.bar label.wide{flex:1 1 240px}
input,select,button{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:7px 10px;min-height:38px;max-width:100%}button{cursor:pointer}input[type=range]{flex:1 1 200px;padding:0}
.box{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:auto}svg{display:block;width:100%;height:560px;touch-action:none}svg line{stroke:var(--muted);stroke-width:1.2}svg line.link{stroke-dasharray:6 4}
svg circle{fill:var(--accent);stroke:var(--card);stroke-width:2}svg .bad circle{fill:var(--bad)}svg .note circle{stroke:var(--text)}svg text{font:12px ui-monospace,Consolas,monospace;fill:var(--text)}svg g{cursor:pointer}svg g.sel circle{stroke:var(--text);stroke-width:4}.off{opacity:.1}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;vertical-align:top;padding:7px 9px;border-bottom:1px solid var(--line);overflow-wrap:anywhere;min-width:90px}code{font:13px ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
p{margin:6px 0;overflow-wrap:anywhere}.muted{color:var(--muted)}.pre{white-space:pre-wrap}[hidden]{display:none!important}@media print{.bar{display:none}}
"""
SCRIPT = r"""
(function(){'use strict';
var raw=document.getElementById('data').textContent,d=JSON.parse(raw),$=function(i){return document.getElementById(i)},NS='http://www.w3.org/2000/svg',MAX=300,ROWS=500;
function el(t,x,p,svg){var n=svg?document.createElementNS(NS,t):document.createElement(t);if(x!=null)n.textContent=String(x);if(p)p.appendChild(n);return n}
function short(v){v=String(v);return v.length>16?v.slice(0,8)+'…'+v.slice(-5):v}
function name(n){return n.label||short(n.address||n.id)}
function num(v){var s=String(v==null?'':v).replace(/,/g,'').trim();return /^-?[0-9]+([.][0-9]+)?(e[-+]?[0-9]+)?$/i.test(s)?Number(s):null}
function when(e){var v=e.timestamp||e.time;if(v==null||v==='')return null;var t=/^[0-9]{9,11}$/.test(String(v))?Number(v)*1000:Date.parse(v);return isNaN(t)?null:t}
var at={},nodes=d.nodes,edges=d.edges.map(function(e,i){return {e:e,i:i,t:when(e),v:num(e.amount!=null?e.amount:e.value),link:String(e.movement||'').indexOf('bridge')===0}});
nodes.forEach(function(n){at[n.id]=n});
var times=[];edges.forEach(function(x){if(x.t!=null&&times.indexOf(x.t)<0)times.push(x.t)});times.sort(function(a,b){return a-b});
// places: the saved ones, else a ring
var placed=nodes.length&&nodes.every(function(n){return num(n.x)!=null&&num(n.y)!=null}),pos={},deg={};
edges.forEach(function(x){deg[x.e.source]=(deg[x.e.source]||0)+1;deg[x.e.target]=(deg[x.e.target]||0)+1});
var order=nodes.slice().sort(function(a,b){return (deg[b.id]||0)-(deg[a.id]||0)||(a.id<b.id?-1:1)}),drawn={};order.slice(0,MAX).forEach(function(n){drawn[n.id]=true});
order.forEach(function(n,i){var ring=Math.floor((Math.sqrt(1+i)-1)/1.6),r=ring*150+(i?90:0),a=i*2.39996;pos[n.id]=placed?[num(n.x),num(n.y)]:[Math.cos(a)*r,Math.sin(a)*r]});
var assets=[];edges.forEach(function(x){var a=x.e.asset;if(a!=null&&a!==''&&assets.indexOf(String(a))<0)assets.push(String(a))});assets.sort().forEach(function(a){var o=el('option',a,$('asset'));o.value=a});
var svg=$('g'),lines={},dots={},sel=null,view;
function draw(){var xs=[],ys=[];nodes.forEach(function(n){if(drawn[n.id]){xs.push(pos[n.id][0]);ys.push(pos[n.id][1])}});
if(!xs.length)return;var x0=Math.min.apply(0,xs)-90,y0=Math.min.apply(0,ys)-60;view=[x0,y0,Math.max(300,Math.max.apply(0,xs)+90-x0),Math.max(200,Math.max.apply(0,ys)+60-y0)];box();
edges.forEach(function(x){var e=x.e,k=JSON.stringify([e.source,e.target,x.link]);if(!drawn[e.source]||!drawn[e.target]||e.source===e.target)return;
if(!lines[k]){var a=pos[e.source],b=pos[e.target],q=Math.hypot(b[0]-a[0],b[1]-a[1])||1,l=el('line',null,svg,true);l.setAttribute('x1',a[0]);l.setAttribute('y1',a[1]);l.setAttribute('x2',b[0]-(b[0]-a[0])/q*11);l.setAttribute('y2',b[1]-(b[1]-a[1])/q*11);l.setAttribute('marker-end','url(#arrow)');if(x.link)l.setAttribute('class','link');lines[k]={l:l,has:[]}}lines[k].has.push(x.i)});
nodes.forEach(function(n){if(!drawn[n.id])return;var g=el('g',null,svg,true),p=pos[n.id];g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label','Show '+name(n));
var c=el('circle',null,g,true);c.setAttribute('cx',p[0]);c.setAttribute('cy',p[1]);c.setAttribute('r',9);var t=el('text',name(n).slice(0,28)+(n.note?' ✎':''),g,true);t.setAttribute('x',p[0]);t.setAttribute('y',p[1]-14);t.setAttribute('text-anchor','middle');
g.dataset.kind=(/confirmed|potential/i.test(n.sanctions||'')?'bad ':'')+(n.note?'note':'');dots[n.id]=g;g.addEventListener('click',function(){pick(n.id)});g.addEventListener('keydown',function(ev){if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();pick(n.id)}})})}
function box(){svg.setAttribute('viewBox',view.join(' '))}
function zoom(f){var w=view[2]*f,h=view[3]*f;view=[view[0]+(view[2]-w)/2,view[1]+(view[3]-h)/2,w,h];box()}
function pick(id){sel=sel===id?null:id;run()}
function shown(){var q=$('q').value.trim().toLowerCase(),a=$('asset').value,lo=num($('lo').value),hi=num($('hi').value),from=$('from').value?Date.parse($('from').value+'T00:00:00Z'):null,to=$('to').value?Date.parse($('to').value+'T23:59:59.999Z'):null,
step=$('step').value==='all'?null:times[Number($('time').value)];
return edges.filter(function(x){var e=x.e;if(a&&String(e.asset)!==a)return false;if((lo!=null||hi!=null)&&(x.v==null||(lo!=null&&x.v<lo)||(hi!=null&&x.v>hi)))return false;
if((from!=null||to!=null)&&(x.t==null||(from!=null&&x.t<from)||(to!=null&&x.t>to)))return false;if(step!=null&&(x.t==null||x.t>step))return false;if(sel&&e.source!==sel&&e.target!==sel)return false;
if(q){var s=[e.tx_hash,e.hash,e.asset,e.amount,e.data_source],n1=at[e.source]||{},n2=at[e.target]||{};[n1,n2].forEach(function(n){s.push(n.id,n.address,n.label,n.note,n.category)});if(s.join('\n').toLowerCase().indexOf(q)<0)return false}return true})}
function run(){var on=shown(),ids={},ends={},q=$('q').value.trim().toLowerCase(),filtered=on.length<edges.length;on.forEach(function(x){ids[x.i]=ends[x.e.source]=ends[x.e.target]=true});
// a match among addresses that have no transfer left
nodes.forEach(function(n){if(n.id===sel||(q&&[n.id,n.address,n.label,n.note,n.category].join('\n').toLowerCase().indexOf(q)>-1))ends[n.id]=true});
Object.keys(lines).forEach(function(k){lines[k].l.classList.toggle('off',!lines[k].has.some(function(i){return ids[i]}))});
Object.keys(dots).forEach(function(i){dots[i].setAttribute('class',dots[i].dataset.kind+(i===sel?' sel':'')+((filtered||q||sel)&&!ends[i]?' off':''))});
var b=$('rows');b.textContent='';on.slice().sort(function(x,y){return (x.t==null)-(y.t==null)||x.t-y.t||x.i-y.i}).slice(0,ROWS).forEach(function(x){var e=x.e,r=el('tr',null,b);el('td',x.t==null?'unknown':new Date(x.t).toISOString().slice(0,19).replace('T',' '),r);
[e.source,e.target].forEach(function(i){var c=el('td',null,r),n=at[i]||{id:i};if(n.label){el('div',n.label,c)}el('code',n.address||n.id,c)});el('td',(e.amount!=null?e.amount:e.value!=null?e.value:'unknown')+' '+(e.asset||''),r);
var c=el('td',null,r);el('code',e.tx_hash||e.hash||(x.link?'':'not given'),c);if(x.link)el('div','Bridge correlation, not a transfer',c);if(e.imported)el('div','Imported, not checked by AMLPro',c)});
var no=edges.filter(function(x){return x.t==null}).length;$('count').textContent=on.length+' of '+edges.length+' entries shown'+(on.length>ROWS?' (the first '+ROWS+' in the table)':'')+(no?'. '+no+' have no known time and are hidden by a date filter and the replay':'')+'.';
var s=$('sel');s.textContent='';if(sel){var n=at[sel];el('h2','Selected address',s);Object.keys(n).forEach(function(k){if(k==='x'||k==='y'||k==='id')return;var p=el('p',null,s);el('span',k.replace(/_/g,' ')+': ',p).className='muted';el('span',n[k],p).className='pre'});var u=el('button','Show all again',s);u.type='button';u.addEventListener('click',function(){pick(sel)})}
var t=$('step').value==='all'?null:times[Number($('time').value)];$('now').textContent=t==null?'All times':'Up to '+new Date(t).toISOString().slice(0,19).replace('T',' ')+' UTC'}
var timer=null;function stop(){if(timer){clearInterval(timer);timer=null}$('play').textContent='Play'}
function go(i){$('step').value='on';$('time').value=Math.max(0,Math.min(times.length-1,i));run()}
$('play').addEventListener('click',function(){if(timer){stop();return}if(!times.length)return;if($('step').value==='all'||Number($('time').value)>=times.length-1)go(0);$('play').textContent='Pause';timer=setInterval(function(){var i=Number($('time').value);if(i>=times.length-1){stop();return}go(i+1)},900)});
$('back').addEventListener('click',function(){stop();go(Number($('time').value)-1)});$('next').addEventListener('click',function(){stop();go($('step').value==='all'?0:Number($('time').value)+1)});$('time').addEventListener('input',function(){stop();go(Number($('time').value))});
$('whole').addEventListener('click',function(){stop();$('step').value='all';run()});$('time').max=Math.max(0,times.length-1);if(!times.length)['play','back','next','time'].forEach(function(i){$(i).disabled=true});
['q','asset','lo','hi','from','to'].forEach(function(i){$(i).addEventListener('input',run)});$('clear').addEventListener('click',function(){stop();['q','asset','lo','hi','from','to'].forEach(function(i){$(i).value=''});$('step').value='all';sel=null;run()});
$('in').addEventListener('click',function(){zoom(.75)});$('out').addEventListener('click',function(){zoom(1.33)});$('fit').addEventListener('click',function(){svg.textContent='';lines={};dots={};arrow();draw();run()});
var drag=null;svg.addEventListener('pointerdown',function(e){if(!e.target.closest('g'))drag=[e.clientX,e.clientY,view.slice()]});window.addEventListener('pointerup',function(){drag=null});
svg.addEventListener('pointermove',function(e){if(!drag)return;var k=Math.max(drag[2][2]/svg.clientWidth,drag[2][3]/svg.clientHeight);view=[drag[2][0]-(e.clientX-drag[0])*k,drag[2][1]-(e.clientY-drag[1])*k,drag[2][2],drag[2][3]];box()});
function arrow(){var f=el('defs',null,svg,true),m=el('marker',null,f,true);[['id','arrow'],['viewBox','0 0 8 8'],['refX',7],['refY',4],['markerWidth',7],['markerHeight',7],['orient','auto']].forEach(function(a){m.setAttribute(a[0],a[1])});var p=el('path',null,m,true);p.setAttribute('d','M0 0L8 4L0 8z');p.setAttribute('fill','currentColor')}
if(nodes.length>MAX)$('cut').textContent='The '+MAX+' addresses with the most entries are drawn. The table and the filters use all '+nodes.length+'.';
var noted=nodes.filter(function(n){return n.note});$('noted').hidden=!noted.length;noted.forEach(function(n){var p=el('p',null,$('notes'));el('code',name(n)+': ',p);el('span',n.note,p).className='pre'});
var say=$('check');if(window.crypto&&crypto.subtle){crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw)).then(function(h){var x=[].map.call(new Uint8Array(h),function(b){return b.toString(16).padStart(2,'0')}).join('');say.textContent=x===$('hash').textContent?'The data matches this SHA-256.':'The data does NOT match this SHA-256. This file was changed or damaged.'},function(){say.textContent='This browser could not check it.'})}else say.textContent='This browser cannot check it here.';
arrow();draw();run()})();
"""


def payload(item: dict, graph: dict) -> dict:
    """What the file holds, and what a reviewer sees before a release."""
    return {"format": "amlpro-graph-workspace", "version": 1, "investigation_id": item.get("id"), "title": item.get("title"), "network": item.get("network"), "address": item.get("address"),
            "notes": item.get("notes") or "", "saved_at": item.get("updated_at"), "snapshot_sha256": item.get("snapshot_sha256"), "snapshot_integrity": item.get("snapshot_integrity"), **graph}


def workspace_html(data: dict) -> tuple[bytes, str]:
    """(file, SHA-256 of the data in it)."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")  # valid JSON, and nothing that a browser reads as markup
    digest, script = hashlib.sha256(text.encode()).hexdigest(), base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    e = lambda v: escape("not given" if v in (None, "") else str(v), quote=True)
    field = lambda i, label, kind, wide="", extra="": f'<label{wide}>{label}<input id="{i}" type="{kind}"{extra}></label>'
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; '
            f'script-src \'sha256-{script}\'; base-uri \'none\'; form-action \'none\'"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">'
            f'<title>AMLPro graph {e(data["title"])}</title><style>{STYLE}</style></head><body><main><h1>{e(data["title"])}</h1>'
            f'<p class="muted">AMLPro saved graph {e(data["investigation_id"])} · {e(data["network"])} · <code>{e(data["address"])}</code> · saved {e(data["saved_at"])}</p>'
            '<p class="muted">This file works without the internet and sends nothing.</p>'
            f'<p>SHA-256 of the data: <code id="hash">{digest}</code> <span id="check" role="status"></span></p>'
            f'<p class="muted">Saved snapshot SHA-256: <code>{e(data["snapshot_sha256"])}</code>, {e(data["snapshot_integrity"])}</p>'
            + (f'<h2>Investigation notes</h2><p class="pre">{e(data["notes"])}</p>' if data["notes"] else "")
            + '<div class="bar">' + field("q", "Search address, name, note or transaction", "search", ' class="wide"') + '<label>Asset<select id="asset"><option value="">All assets</option></select></label>'
            + field("lo", "Amount from", "text", "", ' inputmode="decimal" size="8"') + field("hi", "Amount to", "text", "", ' inputmode="decimal" size="8"') + field("from", "From day (UTC)", "date") + field("to", "To day (UTC)", "date")
            + '<button type="button" id="clear">Clear</button></div>'
            '<p class="muted">Amounts are in the unit of each asset, so choose an asset before you compare them.</p>'
            '<div class="bar"><button type="button" id="play">Play</button><button type="button" id="back">Step back</button><button type="button" id="next">Step on</button><input id="time" type="range" min="0" value="0" aria-label="Time of the replay">'
            '<button type="button" id="whole">All times</button><span id="now" class="muted" role="status"></span><select id="step" hidden aria-hidden="true"><option value="all">all</option><option value="on">on</option></select></div>'
            '<div class="bar"><button type="button" id="in">Zoom in</button><button type="button" id="out">Zoom out</button><button type="button" id="fit">Fit</button></div>'
            '<div class="box"><svg id="g" role="group" aria-label="Addresses and transfers"></svg></div><p id="cut" class="muted"></p><p id="count" class="muted" role="status"></p><section id="sel"></section>'
            '<section id="noted" hidden><h2>Notes on addresses</h2><div id="notes"></div></section>'
            '<h2>Transfers</h2><div class="box"><table><thead><tr><th scope="col">Time (UTC)</th><th scope="col">From</th><th scope="col">To</th><th scope="col">Amount</th><th scope="col">Transaction</th></tr></thead><tbody id="rows"></tbody></table></div>'
            '<h2>How to read this</h2>' + "".join(f'<p class="muted">{e(n)}</p>' for n in NOTES)
            + f'<noscript><p>This page needs its built-in script to draw the graph. The data stands in the file as JSON.</p></noscript></main><script type="application/json" id="data">{text}</script><script>{SCRIPT}</script></body></html>')
    return page.encode("utf-8", "replace"), digest

