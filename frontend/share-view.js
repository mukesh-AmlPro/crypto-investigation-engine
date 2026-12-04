// AMLPro public read-only viewer for shared investigations. No sign-in, no cookies needed.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const short = a => { a = String(a || ''); return a.length > 18 ? a.slice(0, 8) + '…' + a.slice(-6) : a; };
  const token = decodeURIComponent((location.hash || '').slice(1));
  const tbl = (head, rows) => rows.length ? '<table><thead><tr>' + head.map(h => `<th>${esc(h)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</tbody></table>' : '<p class="muted">None</p>';

  async function open(password) {
    if (!token) { $('msg').textContent = 'This link is incomplete.'; return; }
    const r = await fetch('/api/v1/public/share/view', {method: 'POST', credentials: 'omit',
      headers: {'Content-Type': 'application/json', 'Accept': 'application/json'},
      body: JSON.stringify(password ? {token, password} : {token})});
    let d = {}; try { d = await r.json(); } catch {}
    const detail = d.detail && (d.detail.message || d.detail);
    if (r.status === 401) {
      $('msg').classList.add('hidden'); $('pwBox').classList.remove('hidden');
      $('pwMsg').textContent = d.detail && d.detail.code === 'password_incorrect' ? 'Wrong password.' : '';
      return;
    }
    if (!r.ok) { $('pwBox').classList.add('hidden'); $('msg').classList.remove('hidden'); $('msg').innerHTML = `<span class="error">${esc(detail || 'This link cannot be opened.')}</span>`; return; }
    render(d);
  }

  function render(d) {
    $('pwBox').classList.add('hidden'); $('msg').classList.add('hidden'); $('content').classList.remove('hidden');
    $('wm').textContent = Array(60).fill(d.watermark).join('   ');
    $('wm').style.whiteSpace = 'normal';
    document.title = 'AMLPro — ' + d.title + ' (shared, read-only)';
    $('title').textContent = d.title;
    $('meta').innerHTML = `${esc(d.network || '')} · subject <span class="mono">${esc(d.address || '—')}</span> · saved ${esc(d.saved_at || '')}`;
    $('wmText').textContent = d.watermark + ' · content SHA-256 ' + d.share.content_sha256;
    const s = d.summary || {};
    const parts = [];
    if (s.trace_summary) parts.push(tbl(Object.keys(s.trace_summary), [Object.values(s.trace_summary).map(v => esc(typeof v === 'object' ? JSON.stringify(v) : v))]));
    if (s.canvas_summary) parts.push(`<p>${esc(s.canvas_summary.addresses)} addresses · ${esc(s.canvas_summary.transfers)} transfers</p>`);
    if (s.exposures && s.exposures.length) parts.push('<p><b>Exposure found at the time of sharing</b></p>' + tbl(['Address', 'Exposure', 'Hop', 'Reason'],
      s.exposures.map(x => [`<span class="mono">${esc(x.address)}</span>`, esc(x.exposure), esc(x.hop), esc([x.sanctions].concat(x.labels || []).filter(Boolean).join(' · '))])));
    $('summary').innerHTML = parts.join('') || '<p class="muted">No summary was saved with this investigation.</p>';
    const g = d.graph || {nodes: [], edges: []};
    drawGraph(g);
    $('graphNote').textContent = (g.truncated ? 'The graph was truncated for sharing. ' : '') + 'Static snapshot; columns show hops from the subject where known.';
    $('nodes').innerHTML = tbl(['Address', 'Hop', 'Labels', 'Sanctions'], g.nodes.map(n => [`<span class="mono">${esc(n.address)}</span>` + (n.name ? `<br>${esc(n.name)}` : ''),
      esc(n.hop ?? '—'), esc((n.labels || []).join(', ') || '—'), (n.flagged ? '<span class="error">⚠ </span>' : '') + esc(n.sanctions || '—')]));
    $('edges').innerHTML = tbl(['From', 'To', 'Asset', 'Amount', 'Time', 'Transaction'], g.edges.map(e => [`<span class="mono">${esc(short(e.from))}</span>`,
      `<span class="mono">${esc(short(e.to))}</span>`, esc(e.asset), esc(e.amount), esc(e.timestamp || '—'), `<span class="mono">${esc(e.tx_hash)}</span>`]));
    if (d.notes) { $('notesCard').classList.remove('hidden'); $('notes').textContent = d.notes; }
    $('statement').textContent = d.statement;
  }

  function drawGraph(g) {
    const svg = $('graph'), W = 1100, H = 440, ns = 'http://www.w3.org/2000/svg';
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const cols = {};
    g.nodes.forEach((n, i) => { const c = Number.isInteger(n.hop) ? n.hop : (i % 6); (cols[c] = cols[c] || []).push(n); });
    const keys = Object.keys(cols).map(Number).sort((a, b) => a - b), pos = {};
    keys.forEach((c, ci) => cols[c].forEach((n, ri) => {
      pos[n.address] = {x: 70 + ci * ((W - 140) / Math.max(1, keys.length - 1 || 1)), y: (ri + 1) * H / (cols[c].length + 1)};
    }));
    const add = (tag, attrs, text) => { const el = document.createElementNS(ns, tag); Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v)); if (text) el.textContent = text; svg.appendChild(el); return el; };
    g.edges.forEach(e => { const a = pos[e.from], b = pos[e.to]; if (a && b) add('line', {x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: '#597a9c', 'stroke-width': 1.5}); });
    g.nodes.forEach(n => { const p = pos[n.address]; if (!p) return;
      add('circle', {cx: p.x, cy: p.y, r: n.role === 'seed' ? 11 : 8, fill: n.flagged ? '#5a1f2b' : '#172f49', stroke: n.flagged ? '#fa7185' : (n.role === 'seed' ? '#4fe0b3' : '#46c6d6'), 'stroke-width': 2});
      add('text', {x: p.x, y: p.y + 22, fill: '#dcecff', 'font-size': 10, 'text-anchor': 'middle'}, (n.labels && n.labels[0]) || short(n.address)); });
  }

  $('pwForm').addEventListener('submit', ev => { ev.preventDefault(); open($('pw').value).catch(() => { $('pwMsg').textContent = 'Could not reach AMLPro.'; }); });
  open().catch(() => { $('msg').innerHTML = '<span class="error">Could not reach AMLPro.</span>'; });
})();
