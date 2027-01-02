// AMLPro: 3D view, evidence digest and CSV export for the investigation canvas (Phase B A13).
// The 3D view draws the model the 2D canvas is showing; both views show the same evidence digest, so an analyst
// can confirm they describe the same transfers. Selecting in 3D opens the same evidence panel as in 2D.
'use strict';

// Model of what the 2D canvas currently shows (filters, collapsed branches and hidden addresses applied).
function fc3dModel() {
  const visible = FC.visible || new Set(FC.seed ? [FC.seed] : []);
  const nodes = [...visible].map(id => FC.nodes.get(id)).filter(Boolean).map(n => ({
    id: n.id, title: String(fcTitle(n)).slice(0, 28), cls: fcIsBridge(n) ? 'bridge' : fcNodeClass(n), x: n.x || 0, y: n.y || 0,
    net: n.net, seed: n.id === FC.seed}));
  const edges = fcEdges().filter(e => visible.has(e.from) && visible.has(e.to)).map(e => ({
    key: e.key, from: e.from, to: e.to, link: false, txs: e.txs.map(t => t.tx_hash).filter(Boolean).sort(),
    hot: [FC.nodes.get(e.from), FC.nodes.get(e.to)].some(n => n && ['bad', 'risk'].includes(fcNodeClass(n)))}));
  FC.links.forEach((l, i) => { if (visible.has(l.from) && visible.has(l.to)) edges.push({key: 'link:' + i, from: l.from, to: l.to, link: true, txs: [l.source_tx, l.dest_tx].filter(Boolean).sort(), hot: false}); });
  const networks = [...new Set(nodes.map(n => n.net))].sort((a, b) => (a === FC.net ? -1 : b === FC.net ? 1 : a.localeCompare(b)));
  return {nodes, edges, networks};
}

// Canonical text of the evidence behind the drawing: addresses and, per connection, the sorted transaction hashes.
function fcEvidenceCanon(model) {
  const nodes = model.nodes.map(n => n.id).sort();
  const edges = model.edges.map(e => `${e.link ? 'link' : 'tx'}|${e.from}|${e.to}|${e.txs.join(',')}`).sort();
  return JSON.stringify({nodes, edges});
}

async function fcEvidenceDigest(model) {
  const bytes = new TextEncoder().encode(fcEvidenceCanon(model));
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, '0')).join('');
}

// Spreadsheet-safe CSV cell: quotes, and a leading apostrophe for values a spreadsheet would treat as a formula.
function fcCsvCell(v) {
  let s = v == null ? '' : String(v);
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
  return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

function fcTransfersCsv(digest) {
  const head = ['network', 'tx_hash', 'from_address', 'to_address', 'asset', 'amount', 'timestamp', 'source', 'retrieved_at', 'token_contract', 'status'];
  const opened = [...(FC.cache || new Map()).values()], partial = opened.filter(c => c.next_cursor).length;
  const rows = fcVisibleTx().filter(t => FC.visible && FC.visible.has(tFrom(t)) && FC.visible.has(tTo(t)))
    .map(t => [tNet(t), t.tx_hash, t.from_address, t.to_address, t.asset, t.amount, t.timestamp, t.source || 'unknown', t.retrieved_at || '', t.contract || '', t.status || ''])
    .sort((a, b) => (a[6] || '').localeCompare(b[6] || '') || String(a[1]).localeCompare(String(b[1])));
  return ['# AMLPro fund-flow transfers as shown on the canvas (filters applied). Evidence digest sha256:' + digest,
    '# Fund movement does not establish ownership or control. Imported records require independent verification.',
    `# Coverage: ${opened.length} address histories opened, ${partial} of them not read to the beginning${partial ? ', so older transfers can be missing' : ''}.`,
    head.join(','), ...rows.map(r => r.map(fcCsvCell).join(','))].join('\r\n') + '\r\n';
}

const FC3D = {on: false, api: null, mod: null, seq: 0};

function fc3dSetDigest(text) { const el = $('fcDigest'); if (el) el.textContent = text; }

async function fc3dRefreshDigest() {
  if (!FC.seed) { fc3dSetDigest(''); return; }
  try { const d = await fcEvidenceDigest(fc3dModel()); fc3dSetDigest('Evidence digest ' + d.slice(0, 16) + '… (same in 2D, 3D and exports)'); }
  catch (e) { fc3dSetDigest(''); }
}

function fc3dFallback(message) {
  $('fc3d').innerHTML = `<div class="message">${escapeHtml(message)} The 2D canvas and the transfer table below show the same evidence.</div>`;
}

async function fc3dDraw() {
  const seq = ++FC3D.seq, model = fc3dModel();
  if (FC3D.api) { FC3D.api.destroy(); FC3D.api = null; }
  const box = $('fc3d'); box.innerHTML = '';
  if (!model.nodes.length) return fc3dFallback('Nothing to draw yet.');
  try {
    FC3D.mod = FC3D.mod || await import('./flowgraph3d.bundle.js');
    if (seq !== FC3D.seq || !FC3D.on) return;
    if (!FC3D.mod.webglAvailable()) return fc3dFallback('3D needs WebGL, which this browser has turned off.');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    FC3D.api = FC3D.mod.mount(box, model, {reduced, onSelectNode: id => fcSelectNode(id), onSelectEdge: key => fcSelectEdge(key)});
  } catch (err) { fc3dFallback('The 3D view could not start (' + err.message + ').'); }
  const list = $('fc3dList');
  list.innerHTML = '<option value="">Focus an address…</option>' + model.nodes.map(n => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.title)} · ${escapeHtml(netName(n.net))}</option>`).join('');
}

function fc3dToggle(on) {
  FC3D.on = on;
  $('fc3dBtn').textContent = on ? '2D view' : '3D view';
  $('fc3dBtn').setAttribute('aria-pressed', String(on));
  $('fc3dWrap').classList.toggle('hidden', !on);
  $('fcWrap').classList.toggle('hidden', on);
  if (on) fc3dDraw();
  else if (FC3D.api) { FC3D.api.destroy(); FC3D.api = null; }
}

document.addEventListener('DOMContentLoaded', () => {
  if (!$('fc3dBtn')) return;
  const render2d = fcRender;
  fcRender = function () { render2d(); fc3dRefreshDigest(); if (FC3D.on) fc3dDraw(); };
  $('fc3dBtn').addEventListener('click', () => { if (!FC.seed) return notify('Open a wallet on the canvas first', 'error'); fc3dToggle(!FC3D.on); });
  $('fc3dList').addEventListener('change', () => { const id = $('fc3dList').value; if (!id) return; if (FC3D.api) FC3D.api.focus(id); fcSelectNode(id); });
  $('fcCsv').addEventListener('click', async () => {
    if (!FC.seed) return;
    const digest = await fcEvidenceDigest(fc3dModel());
    download(`amlpro-canvas-${FC.net}-transfers.csv`, fcTransfersCsv(digest), 'text/csv', 'fund_flow_transfers');
  });
});
