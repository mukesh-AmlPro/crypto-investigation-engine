"""JARVIS local web service and status page. Start with:  python -m jarvis   (then open the printed URL).

The page link carries the access token once in the URL fragment (#token=...), which browsers never send to the
server; the page keeps it in sessionStorage and sends it as the X-Jarvis-Token header.
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from jarvis import core

app = FastAPI(title="AMLPro JARVIS", docs_url=None, redoc_url=None, openapi_url=None)
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Referrer-Policy": "no-referrer",
           "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'"}


@app.middleware("http")
async def guard(request: Request, call_next):
    if not core.host_ok(request.headers.get("host")):
        return JSONResponse({"detail": "Unknown host"}, status_code=421, headers=HEADERS)
    if request.url.path.startswith("/api/") and not core.token_ok(request.headers.get("x-jarvis-token")):
        return JSONResponse({"detail": "Access token required"}, status_code=401, headers=HEADERS)
    if request.method not in ("GET", "HEAD"):
        return JSONResponse({"detail": "JARVIS is read-only"}, status_code=405, headers=HEADERS)
    response = await call_next(request)
    for k, v in HEADERS.items():
        response.headers[k] = v
    return response


@app.get("/api/status")
def status():
    s = core.full_status()
    s["summary"] = core.spoken_summary(s)
    return s


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AMLPro JARVIS</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/jarvis.css"></head>
<body><main><h1>AMLPro JARVIS</h1><p id="summary">Loading…</p><div id="cards"></div>
<p class="hint">Local only (127.0.0.1). Read-only: JARVIS takes no actions yet.</p></main>
<script src="/static/jarvis.js"></script></body></html>"""

CSS = """body{margin:0;font:15px/1.5 Inter,system-ui,sans-serif;background:#f6f7f9;color:#101828}main{max-width:980px;margin:0 auto;padding:28px}
h1{margin:0 0 6px}#summary{font-size:17px;background:#fff4ec;border:1px solid #fed7aa;border-radius:12px;padding:12px 14px}
#cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px;margin-top:14px}
.card{background:#fff;border:1px solid #eceef2;border-radius:14px;padding:14px 16px;box-shadow:0 1px 2px #1018280a}
.card h2{font-size:15px;margin:0 0 8px}.ok{color:#079455}.bad{color:#d92d20}.unk{color:#b54708}.hint{color:#667085;font-size:13px}
ul{margin:4px 0;padding-left:18px}li{margin:2px 0}"""

JS = """'use strict';
(function () {
  const m = location.hash.match(/token=([A-Za-z0-9_-]+)/);
  if (m) { sessionStorage.setItem('jarvis_token', m[1]); history.replaceState(null, '', location.pathname); }
  const token = sessionStorage.getItem('jarvis_token');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const state = s => s === 'ok' ? '<b class="ok">OK</b>' : `<b class="${s === 'degraded' ? 'bad' : 'unk'}">${esc((s || 'unknown').toUpperCase())}</b>`;
  function card(title, sec, body) { return `<div class="card"><h2>${esc(title)} · ${state(sec && sec.status)}</h2>${sec && sec.status === 'ok' ? body : `<p class="hint">${esc((sec && sec.error) || 'Not available')}</p>`}</div>`; }
  async function load() {
    if (!token) { document.getElementById('summary').textContent = 'Open the link printed by "python -m jarvis".'; return; }
    const r = await fetch('/api/status', {headers: {'X-Jarvis-Token': token}});
    if (!r.ok) { document.getElementById('summary').textContent = 'Access denied. Open the link printed by "python -m jarvis" again.'; return; }
    const s = await r.json();
    document.getElementById('summary').textContent = s.summary;
    const rm = s.roadmap, g = s.github, repo = s.repository, pc = s.pc;
    document.getElementById('cards').innerHTML =
      card('Roadmap', rm, `<p><b>${esc(rm.overall)}%</b> overall</p><ul>${(rm.sections || []).map(x => `<li>${esc(x.id)} ${esc(x.name)}: ${esc(x.percent)}%</li>`).join('')}</ul>`) +
      card('Waiting on you', rm, `<ul>${(rm.waiting_on_owner || []).map(x => `<li>${esc(x)}</li>`).join('') || '<li>Nothing</li>'}</ul>`) +
      card('GitHub', g, `<p>Main ${esc(g.main && g.main.commit)}: ${esc(g.main && g.main.message)}</p><p>Checks: ${esc(JSON.stringify(g.main && g.main.checks))}</p><ul>${(g.open_pull_requests || []).map(p => `<li>#${esc(p.number)} ${esc(p.title)}</li>`).join('') || '<li>No open pull requests</li>'}</ul>`) +
      card('Production', s.production, `<p>HTTP ${esc(s.production.http)}</p>`) +
      card('This repository', repo, `<p>Branch ${esc(repo.branch)}<br>${esc(repo.last_commit)}<br>${esc(repo.uncommitted_files)} uncommitted file(s)</p>`) +
      card('This PC', pc, `<p>CPU ${esc(pc.cpu_percent)}% · RAM ${esc(pc.memory_percent)}% of ${esc(pc.memory_total_gb)} GB · disk free ${esc(pc.disk_free_gb)} GB</p><ul>${(pc.top_memory || []).map(p => `<li>${esc(p.name)} ${esc(p.memory_percent)}%</li>`).join('')}</ul>`) +
      `<div class="card"><h2>Next action</h2><p>${esc(s.next_action)}</p><p class="hint">Updated ${esc(s.generated_at)}</p></div>`;
  }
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
