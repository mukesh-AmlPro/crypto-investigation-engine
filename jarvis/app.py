"""JARVIS local web service and status page. Start with:  python -m jarvis   (then open the printed URL).

The page link carries the access token once in the URL fragment (#token=...), which browsers never send to the
server; the page keeps it in sessionStorage and sends it as the X-Jarvis-Token header.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from jarvis import actions, core


class Proposal(BaseModel):
    action: str = Field(max_length=40)


class Decision(BaseModel):
    action: str = Field(max_length=40)
    approve: bool = False

@asynccontextmanager
async def lifespan(_app):
    from jarvis import remote, reports
    phone = remote.start()  # phone approvals: does nothing unless the owner set the Telegram variables
    if os.getenv("JARVIS_REPORTS", "on").lower() != "off":
        reports.start(send=phone.send if phone else None)  # daily report + alerts on important changes
    yield


app = FastAPI(title="AMLPro JARVIS", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Referrer-Policy": "no-referrer",
           "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; media-src blob:; frame-ancestors 'none'"}


@app.middleware("http")
async def guard(request: Request, call_next):
    if not core.host_ok(request.headers.get("host")):
        return JSONResponse({"detail": "Unknown host"}, status_code=421, headers=HEADERS)
    if request.url.path.startswith("/api/") and not core.token_ok(request.headers.get("x-jarvis-token")):
        return JSONResponse({"detail": "Access token required"}, status_code=401, headers=HEADERS)
    writes = request.url.path.startswith("/api/actions") or request.url.path == "/api/shutdown"
    if request.method not in ("GET", "HEAD") and not (writes and request.method == "POST"):
        return JSONResponse({"detail": "Only approval-gated actions accept POST"}, status_code=405, headers=HEADERS)
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin.lower() not in (f"http://127.0.0.1:{core.PORT}", f"http://localhost:{core.PORT}"):
        return JSONResponse({"detail": "Cross-site request refused"}, status_code=403, headers=HEADERS)
    response = await call_next(request)
    for k, v in HEADERS.items():
        response.headers[k] = v
    return response


@app.get("/health")
def health():
    """Public liveness check used by `python -m jarvis stop/status`; reveals nothing but the service name."""
    return {"service": "amlpro-jarvis"}


@app.get("/api/status")
def status():
    from jarvis import hindi
    s = core.full_status()
    s["summary"] = core.spoken_summary(s)
    s["summary_hi"] = hindi.greeting(s)
    return s


@app.get("/api/ask")
def ask(q: str = ""):
    """A typed or spoken question in Hindi/Hinglish/English → a read-only answer in Hindi."""
    from jarvis import hindi
    kind = hindi.intent(q[:300])
    if kind == "action":
        key = hindi.action_key(q[:300])
        if key:  # the page proposes it with POST /api/actions; nothing runs until the owner says yes
            a = actions.ACTIONS[key]
            return {"intent": "action", "action": key,
                    "answer": hindi.ask_permission(a["title_hi"], actions.APPROVAL_SECONDS)}
    if kind == "unknown":  # unlisted action requests keep the fixed refusal above; only questions go to the model
        from jarvis import brain
        if brain.enabled():  # anything else: general knowledge, how-to, AMLPro questions (text only, never an action)
            return {"intent": "chat", "answer": brain.answer(q[:1000], core.full_status())}
    s = core.full_status() if kind not in ("action", "unknown", "help") else {}
    return {"intent": kind, "answer": hindi.reply(kind, s)}


@app.get("/api/tts")
async def tts(text: str = ""):
    """Natural male Hindi voice (optional edge-tts). 404 when not installed: the page then uses the browser voice."""
    from fastapi import Response
    from jarvis import tts as voice
    if not voice.available() or not text.strip():
        return JSONResponse({"detail": "Neural voice not installed"}, status_code=404, headers=HEADERS)
    try:
        audio = await voice.synthesize(text[:1500])
    except Exception:
        return JSONResponse({"detail": "Voice service unreachable"}, status_code=502, headers=HEADERS)
    return Response(audio, media_type="audio/mpeg", headers=HEADERS)


def _say(item: dict) -> dict:
    from jarvis import hindi
    item["say"] = (hindi.ask_permission(item["title_hi"], actions.APPROVAL_SECONDS) if item["state"] == "pending"
                   else hindi.outcome(item["state"], item["title_hi"]))
    return item


@app.post("/api/shutdown")
def shutdown(request: Request):
    """Stop JARVIS (used by `python -m jarvis stop` and the Stop shortcut). Token required, local only."""
    server = getattr(request.app.state, "server", None)
    if server is not None:
        server.should_exit = True
    actions.audit("stopped", by="owner")
    return {"stopping": True}


@app.get("/api/actions")
def list_actions():
    return {"available": {k: {"title": v["title"], "title_hi": v["title_hi"], "remote_ok": v["remote_ok"]}
                          for k, v in actions.ACTIONS.items()},
            "proposals": [_say(i) for i in actions.APPROVALS.listing()]}


@app.post("/api/actions/propose")
def propose(body: Proposal):
    try:
        return _say(actions.APPROVALS.propose(body.action, source="page"))
    except ValueError:
        raise HTTPException(400, "Unknown action")
    except PermissionError as exc:
        raise HTTPException(429, str(exc))


@app.post("/api/actions/{pid}/decide")
def decide(pid: str, body: Decision):
    """The owner's yes or no, from the page button or a spoken/typed हाँ on this PC. Bound to one id and action."""
    try:
        return _say(actions.APPROVALS.decide(pid, body.action, body.approve is True, channel="local"))
    except LookupError:
        raise HTTPException(404, "No such proposal")
    except PermissionError as exc:
        raise HTTPException(409, str(exc))


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AMLPro JARVIS</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/jarvis.css"></head>
<body><main><h1>AMLPro JARVIS</h1><p id="summary">Loading…</p>
<div class="row"><button id="speak" type="button">🔊 हिंदी में सुनाओ</button><button id="stop" type="button">■ रोको</button>
<form id="askForm"><input id="ask" maxlength="300" placeholder="पूछिए: स्टेटस क्या है? मेरा क्या काम बाकी है?" aria-label="Ask JARVIS"><button type="submit">पूछो</button></form></div>
<p id="answer" class="answer" aria-live="polite"></p>
<div id="pending" class="pending" hidden><p id="pendingText"></p><div class="row"><button id="yes" type="button">✔ हाँ, करो</button><button id="no" type="button" class="ghost">✖ नहीं</button></div>
<p class="hint">यह मंज़ूरी सिर्फ़ इसी एक काम के लिए है और 2 मिनट में खत्म हो जाती है। ऊपर के बॉक्स में "हाँ" लिखना भी चलेगा।</p></div>
<div id="cards"></div>
<p class="hint">Local only (127.0.0.1). JARVIS acts only after your yes, one action at a time; everything is written to the audit log.</p></main>
<script src="/static/jarvis.js"></script></body></html>"""

CSS = """body{margin:0;font:15px/1.5 Inter,system-ui,sans-serif;background:#f6f7f9;color:#101828}main{max-width:980px;margin:0 auto;padding:28px}
h1{margin:0 0 6px}#summary{font-size:17px;background:#fff4ec;border:1px solid #fed7aa;border-radius:12px;padding:12px 14px}
#cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px;margin-top:14px}
.card{background:#fff;border:1px solid #eceef2;border-radius:14px;padding:14px 16px;box-shadow:0 1px 2px #1018280a}
.card h2{font-size:15px;margin:0 0 8px}.ok{color:#079455}.bad{color:#d92d20}.unk{color:#b54708}.hint{color:#667085;font-size:13px}
ul{margin:4px 0;padding-left:18px}li{margin:2px 0}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.row form{display:flex;gap:8px;flex:1;min-width:280px}
input{flex:1;padding:10px 12px;border:1px solid #d0d5dd;border-radius:10px;font:inherit}
button{border:0;border-radius:10px;padding:10px 14px;font:inherit;font-weight:700;background:linear-gradient(135deg,#ff8a3d,#f26b1d);color:#fff;cursor:pointer}
#stop,.ghost{background:#fff;color:#344054;border:1px solid #d0d5dd}
.pending{margin-top:12px;background:#ecfdf3;border:1px solid #abefc6;border-radius:12px;padding:12px 14px}.pending p{margin:0 0 6px;font-size:16px}.answer{font-size:16px;color:#344054;min-height:1.5em}"""

JS = """'use strict';
(function () {
  const m = location.hash.match(/token=([A-Za-z0-9_-]+)/);
  if (m) { sessionStorage.setItem('jarvis_token', m[1]); history.replaceState(null, '', location.pathname); }
  const token = sessionStorage.getItem('jarvis_token');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const state = s => s === 'ok' ? '<b class="ok">OK</b>' : `<b class="${s === 'degraded' ? 'bad' : 'unk'}">${esc((s || 'unknown').toUpperCase())}</b>`;
  function card(title, sec, body) { return `<div class="card"><h2>${esc(title)} · ${state(sec && sec.status)}</h2>${sec && sec.status === 'ok' ? body : `<p class="hint">${esc((sec && sec.error) || 'Not available')}</p>`}</div>`; }
  let lastHi = '';
  async function load() {
    if (!token) { document.getElementById('summary').textContent = 'Open the link printed by "python -m jarvis".'; return; }
    const r = await fetch('/api/status', {headers: {'X-Jarvis-Token': token}});
    if (!r.ok) { document.getElementById('summary').textContent = 'Access denied. Open the link printed by "python -m jarvis" again.'; return; }
    const s = await r.json();
    document.getElementById('summary').textContent = s.summary_hi || s.summary; lastHi = s.summary_hi || '';
    const rm = s.roadmap, g = s.github, repo = s.repository, pc = s.pc;
    document.getElementById('cards').innerHTML =
      card('Roadmap', rm, `<p><b>${esc(rm.overall)}%</b> overall</p><ul>${(rm.sections || []).map(x => `<li>${esc(x.id)} ${esc(x.name)}: ${esc(x.percent)}%</li>`).join('')}</ul>`) +
      card('Waiting on you', rm, `<ul>${(rm.waiting_on_owner || []).map(x => `<li>${esc(x)}</li>`).join('') || '<li>Nothing</li>'}</ul>`) +
      card('GitHub', g, `<p>Main ${esc(g.main && g.main.commit)}: ${esc(g.main && g.main.message)}</p><p>Checks: ${esc(JSON.stringify(g.main && g.main.checks))}</p><p>${(g.open_pull_requests || []).length} open (newest 8):</p><ul>${(g.open_pull_requests || []).slice(0, 8).map(p => `<li>#${esc(p.number)} ${esc(p.title)}</li>`).join('') || '<li>No open pull requests</li>'}</ul>`) +
      card('Production', s.production, `<p>HTTP ${esc(s.production.http)}</p>`) +
      card('This repository', repo, `<p>Branch ${esc(repo.branch)}<br>${esc(repo.last_commit)}<br>${esc(repo.uncommitted_files)} uncommitted file(s)</p>`) +
      card('This PC', pc, `<p>CPU ${esc(pc.cpu_percent)}% · RAM ${esc(pc.memory_percent)}% of ${esc(pc.memory_total_gb)} GB · disk free ${esc(pc.disk_free_gb)} GB</p><ul>${(pc.top_memory || []).map(p => `<li>${esc(p.name)} ${esc(p.memory_percent)}%</li>`).join('')}</ul>`) +
      `<div class="card"><h2>Next action</h2><p>${esc(s.next_action)}</p><p class="hint">Updated ${esc(s.generated_at)}</p></div>`;
  }
  // Hindi speech with the browser's own voices (no install, nothing sent anywhere by speechSynthesis).
  function voice() {
    const vs = speechSynthesis.getVoices().filter(v => /^hi(-|_|$)/i.test(v.lang));
    return vs.find(v => /male|hemant|madhur|google/i.test(v.name)) || vs[0] || null;
  }
  let player = null;
  async function say(text) {
    if (!text) return;
    if (player) { player.pause(); player = null; }
    try {  // natural male Hindi voice when installed (python side, optional); otherwise the browser voice below
      const r = await fetch('/api/tts?text=' + encodeURIComponent(text.slice(0, 1500)), {headers: {'X-Jarvis-Token': token}});
      if (r.ok) { player = new Audio(URL.createObjectURL(await r.blob())); player.play(); return; }
    } catch (e) { /* fall back */ }
    if (!('speechSynthesis' in window)) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    const v = voice(); if (v) u.voice = v;
    u.lang = 'hi-IN'; u.rate = 0.95; u.pitch = 0.9;
    speechSynthesis.speak(u);
  }
  document.getElementById('speak').addEventListener('click', () => say(lastHi));
  document.getElementById('stop').addEventListener('click', () => { if (player) player.pause(); speechSynthesis.cancel(); });
  // Approval-gated actions: JARVIS proposes, the owner says yes (button or typed हाँ), only then it runs.
  let pending = null;
  const YES = /^(haan?|haa|हाँ|हां|हा|yes|ji( haan)?|जी( हाँ)?|ok(ay)?|theek hai|ठीक है|kar do|कर दो|confirm)$/i;
  const NO = /^(nahi?n?|na|नहीं|नही|no|mat karo|मत करो|ruko|रुको|cancel)$/i;
  function post(path, body) {
    return fetch(path, {method: 'POST', headers: {'X-Jarvis-Token': token, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  }
  function show(text) { document.getElementById('answer').textContent = text; say(text); }
  function setPending(p) {
    pending = p && p.state === 'pending' ? p : null;
    const box = document.getElementById('pending');
    box.hidden = !pending;
    if (pending) document.getElementById('pendingText').textContent = pending.say;
  }
  async function decide(approve) {
    if (!pending) return;
    const p = pending; setPending(null);
    const r = await post(`/api/actions/${encodeURIComponent(p.id)}/decide`, {action: p.action, approve});
    const d = r.ok ? await r.json() : {say: 'सर, यह मंज़ूरी अब मान्य नहीं है। दोबारा कहिए।'};
    show(d.say);
    if (approve && r.ok) watch(p.id);
  }
  async function watch(id) {
    for (let i = 0; i < 60; i++) {
      await new Promise(res => setTimeout(res, 3000));
      const r = await fetch('/api/actions', {headers: {'X-Jarvis-Token': token}});
      if (!r.ok) return;
      const item = (await r.json()).proposals.find(x => x.id === id);
      if (item && (item.state === 'done' || item.state === 'failed')) { show(item.say + (item.result ? ` (${item.result})` : '')); return; }
    }
  }
  document.getElementById('yes').addEventListener('click', () => decide(true));
  document.getElementById('no').addEventListener('click', () => decide(false));
  document.getElementById('askForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const box = document.getElementById('ask');
    const q = box.value.trim();
    if (!q || !token) return;
    box.value = '';
    if (pending && YES.test(q)) return decide(true);
    if (pending && NO.test(q)) return decide(false);
    const r = await fetch('/api/ask?q=' + encodeURIComponent(q), {headers: {'X-Jarvis-Token': token}});
    const d = r.ok ? await r.json() : {answer: 'माफ़ कीजिए सर, जवाब नहीं मिल पाया।'};
    if (d.intent === 'action' && d.action) {
      const pr = await post('/api/actions/propose', {action: d.action});
      if (pr.ok) { const p = await pr.json(); setPending(p); show(p.say); return; }
      return show('सर, अभी बहुत सारे अनुरोध आ चुके हैं। थोड़ी देर बाद कहिए।');
    }
    show(d.answer);
  });
  load(); setInterval(load, 120000);
}());"""


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


@app.get("/static/jarvis.css")
def css():
    from fastapi.responses import Response
    return Response(CSS, media_type="text/css")


@app.get("/static/jarvis.js")
def js():
    from fastapi.responses import Response
    return Response(JS, media_type="application/javascript")
