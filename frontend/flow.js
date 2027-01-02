// AMLPro Crypto Investigator: interactive fund-flow canvas.
// Keep provider observations separate from imported records and bridge correlations.
'use strict';
const FC = {net: null, seed: null, nodes: new Map(), tx: new Map(), links: [], memos: [], hl: null, timeline: false, cache: new Map(), view: {k: 1, x: 0, y: 0},
  sel: null, selEdge: null, undo: [], invId: null, panelDir: 'addr', multi: new Set(), compareSelection: new Set(), compareResultVisible: false, collapsed: new Set(), hidden: new Set(), hlMode: '', expanded: new Map()};
const FC_W = 200, FC_H = 58, FC_COL = 350, FC_ROW = 84;
// Below this zoom the 12 px names would be smaller than 4.2 px on the screen: they, the edge labels, the network circles and the arrow heads are
// not painted, and the browser redraws a large canvas several times faster while panning and dragging (S12.20.04). The names stay in the
// accessible names and tooltips, and return when zooming in.
const FC_FAR_ZOOM = 0.35;
const FC_BAD_CATEGORIES = new Set(['sanctioned', 'mixer', 'darknet', 'darknet_market', 'scam', 'fraud', 'ransomware', 'hack', 'hacker', 'stolen_funds', 'terrorist_financing', 'phishing']);
const FC_COLOURS = ['', '#7a4f1f', '#5b3a8a', '#7a5a1f', '#1f6b55', '#7a2a3a'];
const FC_CSS = `
.fcmemo rect{fill:#fff3c4;stroke:#d9a400;stroke-width:1;rx:6}.fcmemo text{fill:#3a2a00;font:12px system-ui,sans-serif}.fcmemo{cursor:move}
#fcSvg{width:100%;height:100%;cursor:grab;user-select:none;touch-action:none}#fcSvg.panning{cursor:grabbing}
.fce path.ln{fill:none;stroke:#a37f5f;opacity:.85}.fce path.hit{fill:none;stroke:transparent;stroke-width:16;cursor:pointer}
.fce.sel path.ln{stroke:#ffd166;opacity:1}.fce text{fill:#cfe0f5;font:600 10.5px Inter,system-ui,sans-serif;pointer-events:none}
.fce rect.lb{fill:#311d0e;stroke:#4a3820;rx:6}.fce.sel rect.lb{stroke:#ffd166}
.fcn{cursor:pointer}.fcn rect.card{fill:#2a1f10;stroke:#996f3f;stroke-width:1.4}.fcn.seed rect.card{stroke:#4fe0b3;stroke-width:2.4}
.fcn.entity rect.card{stroke:#7aa7ff}.fcn.risk rect.card{stroke:#f5a45d;fill:#3a2a1a}.fcn.bad rect.card{stroke:#ff6b81;fill:#4a1a26;stroke-width:2.2}
.fcn.bridge rect.card{stroke:#b18cff;fill:#211a40}.fcn .br{fill:#c9a8ff}.fcl path.ln{stroke:#b18cff;stroke-dasharray:7 5}.fcl rect.lb{stroke:#6b4fb0}
.fce.hl path.ln{stroke:#ffd166;opacity:1;stroke-width:4}.fcn.hl rect.card{stroke:#ffd166;stroke-width:2.6}.fc-dim{opacity:.25}
.fc-day{margin:14px 0 4px;font-weight:800;color:#c9bba2;font-size:12px}.fc-step{display:grid;grid-template-columns:70px minmax(0,1fr) auto;gap:8px;padding:6px 8px;border-left:3px solid #4a3820;margin-left:6px;font-size:12px}
.fcn.sel rect.card{stroke:#ffd166;stroke-width:2.6}.fcn.msel rect.card{stroke:#ffd166;stroke-dasharray:5 3;stroke-width:2.4}.fce.hot path.ln{stroke:#ff9f43;opacity:1}.fcn .col{fill:#ffd166;font:800 11px Inter,system-ui,sans-serif}
#fcPanel .fc-expansion{margin:6px 0;padding:8px;border:1px solid var(--line);border-radius:8px}#fcPanel .fc-expansion summary{min-height:24px;cursor:pointer}#fcPanel .fc-expansion ol{margin:6px 0;padding-left:22px}
#fcPanel .fc-item a[data-fcgo]{display:inline-block;min-height:24px;line-height:24px}#fcPanel .fc-expansion li{overflow-wrap:anywhere;margin:4px 0}#fcPanel .fc-expansion .link{min-height:24px;text-align:left}
.fc-replay{grid-column:1/-1;box-sizing:border-box;min-width:0;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:8px;border:1px solid var(--line);border-radius:10px}.fc-replay.hidden{display:none}.fc-replay input[type=range]{flex:1 1 160px;min-width:0;min-height:24px}
.fc-replay .btn{min-height:32px;padding:4px 12px}.fc-replay output,.fc-replay p{flex:1 1 100%;margin:0;overflow-wrap:anywhere;font-size:12.5px}
.fcn:focus-visible rect.card,.fce:focus-visible path.ln{stroke:#fff;stroke-width:4;opacity:1}.fc-dim:focus-visible{opacity:1}
#fcBand{position:absolute;border:1px dashed #ffd166;background:#ffd16614;pointer-events:none;display:none}.fcn text{pointer-events:none}#fcSvg.fc-far text,#fcSvg.fc-far .fce rect.lb,#fcSvg.fc-far .fcn circle{display:none}#fcSvg.fc-far .fce path.ln{marker-end:none}.fcn .t1{fill:#eaf3ff;font:700 12px Inter,system-ui,sans-serif}
.fcn .t2{fill:#8fa6c4;font:10.5px ui-monospace,Menlo,monospace}.fcn .sym{fill:#221307;font:800 8.5px Inter,system-ui,sans-serif}
.fcn .flag{fill:#ff8fa3;font:800 13px Inter,system-ui,sans-serif}.fcn .note{fill:#ffd166;font:12px sans-serif}
#fcWrap{position:relative;height:calc(100vh - 250px);min-height:520px;background:radial-gradient(circle at 50% 40%,#42291499,transparent 60%),#241409;border:1px solid var(--line);border-radius:12px;overflow:hidden;background-image:radial-gradient(#472d1b 1px,transparent 1px);background-size:22px 22px}
.fc-body{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px}
#fcPanel{width:400px;max-height:calc(100vh - 250px);min-height:520px;overflow:auto;background:#2c1a0c;border:1px solid var(--line);border-radius:12px;padding:14px}
.fc-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}.fc-toolbar .field{padding:8px 10px}.fc-toolbar .btn{padding:8px 12px}
.fc-sep{width:1px;height:26px;background:var(--line);margin:0 4px}
#fcEmpty{position:absolute;inset:0;display:grid;place-items:center;text-align:center;color:#8aa0bd;pointer-events:none;padding:30px}
#fcLegend{position:absolute;left:12px;bottom:10px;display:flex;gap:12px;font-size:11px;color:#c9bba2;background:#0d0b07cc;padding:6px 10px;border-radius:8px}
#fcLegend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px;border:2px solid}
#fcStatus{position:absolute;right:12px;top:10px;font-size:11px;color:#c9bba2;background:#0d0b07cc;padding:6px 10px;border-radius:8px}
#fcZoom{position:absolute;right:12px;bottom:10px;display:flex;flex-direction:column;gap:4px}#fcZoom button{width:30px;height:30px;padding:0}
.fc-item{display:grid;grid-template-columns:36px 34px minmax(0,1fr) auto;gap:6px;align-items:center;padding:6px 4px;border-bottom:1px solid #482f1d;font-size:11.5px}
.fc-item.on{background:rgba(227,178,91,.08)}.fc-dir{font-weight:800;font-size:11px;border-radius:5px;padding:2px 4px;text-align:center}.fc-in{background:#14392f;color:#7ce1bb}.fc-out{background:#4a1a26;color:#ff9aaa}
.fc-sw{display:inline-block;width:20px;height:20px;border-radius:6px;border:2px solid #6f5034;cursor:pointer;vertical-align:middle;margin-right:4px}
.fc-tabs button{background:#3f2816;border:1px solid #4a3820;color:#b9cbe2;border-radius:7px;padding:4px 10px;cursor:pointer;font-size:11px}.fc-tabs button.on{background:#704a2a;color:#fff}
@media(max-width:1100px){.fc-body{grid-template-columns:1fr}#fcPanel{width:auto;min-height:0}}`;
(function injectCss() { const s = document.createElement('style'); s.textContent = FC_CSS; document.head.appendChild(s); })();

const fcNum = v => { const n = parseFloat(v); return isFinite(n) ? n : 0; };
function fcAmt(n) {
  if (!n) return '0'; const a = Math.abs(n);
  if (a >= 1e6) return (n / 1e6).toFixed(2).replace(/\.?0+$/, '') + 'M';
  if (a >= 1e4) return Math.round(n).toLocaleString();
  if (a >= 1) return n.toLocaleString(undefined, {maximumFractionDigits: 4});
  return n.toPrecision(4).replace(/\.?0+$/, '');
}
const nid = (net, a) => net + '|' + fcAddr(a);
const splitId = id => { const i = id.indexOf('|'); return [id.slice(0, i), id.slice(i + 1)]; };
const tNet = t => t.net || FC.net;
const tFrom = t => nid(tNet(t), t.from_address), tTo = t => nid(tNet(t), t.to_address);
// One transfer: two contracts with one symbol stay apart, and so do equal transfers of one transaction (twin, numbered by fcTwins).
const fcKey = t => [tNet(t), t.tx_hash, t.from_address, t.to_address, t.asset, t.amount, t.contract || ''].join('|') + (t.twin ? '|' + t.twin : '');
// The rows of a page that were not read before, with equal transfers of one transaction numbered. The same rule as RepeatedRows on the server:
// equal rows are two transfers when their positions differ, or when one page lists both; between pages a row without a position is a repeat.
function fcTwins(page, before = []) {
  const key = t => [t.tx_hash, t.from_address ?? t.from, t.to_address ?? t.to, t.asset, t.amount, t.contract || '', t.kind || ''].map(v => String(v ?? '').toLowerCase()).join('|'), had = new Map(), here = new Map();
  const put = (m, k, v) => (m.get(k) || m.set(k, []).get(k)).push(v);
  before.forEach(t => put(had, key(t), t.position || null));
  return page.filter(t => {
    if (!t.tx_hash) return true;
    const k = key(t), place = t.position || null, old = had.get(k), now = here.get(k) || [];
    if (old && (place === null || old.includes(null) || old.includes(place)) || place !== null && now.includes(place)) return false;
    const twin = (old || []).length + now.length; if (twin) t.twin = twin;
    put(here, k, place); return true;
  });
}
function fcNodeClass(n) {
  if (/Confirmed|Potential/.test(n.sanctions || '')) return 'bad';
  if ((n.labels || []).some(l => FC_BAD_CATEGORIES.has(String(l.category || '').toLowerCase()))) return 'risk';
  if ((n.labels || []).length) return 'entity';
  return '';
}
const fcIsBridge = n => (n.labels || []).some(l => String(l.category || '').toLowerCase() === 'bridge');
function fcTitle(n) { const l = (n.labels || [])[0]; return n.alias || (l ? l.label : short(n.address)); }

// ------------------------------------------------------------------ state
function fcSnapshot() { return JSON.stringify({nodes: [...FC.nodes.values()], tx: [...FC.tx.values()], links: FC.links, memos: FC.memos, seed: FC.seed, net: FC.net, collapsed: [...FC.collapsed]}); }
function fcPush() { FC.undo.push(fcSnapshot()); if (FC.undo.length > 40) FC.undo.shift(); FC.redo = []; }
function fcRestore(json) {
  const s = JSON.parse(json); FC.net = s.net; FC.seed = s.seed; FC.links = s.links || []; FC.memos = s.memos || []; FC.collapsed = new Set(s.collapsed || []);
  FC.nodes = new Map(s.nodes.map(n => [n.id, n])); FC.tx = new Map(s.tx.map(t => [fcKey(t), t]));
}
function fcEnsureNode(net, address, near, dir) {
  address = fcAddr(address);
  const id = nid(net, address);
  if (FC.nodes.has(id)) return FC.nodes.get(id);
  let x = 0, y = 0;
  if (near) {
    x = near.x + (dir === 'in' ? -FC_COL : FC_COL);
    const taken = [...FC.nodes.values()].filter(n => Math.abs(n.x - x) < FC_W).map(n => n.y);
    for (let i = 0; i < 400; i++) { const cand = near.y + (i % 2 ? 1 : -1) * Math.ceil(i / 2) * FC_ROW;
      if (!taken.some(t => Math.abs(t - cand) < FC_ROW - 4)) { y = cand; break; } }
  }
  const info = fcInfo(net, address);
  const n = {id, net, address, x, y, labels: info.labels || [], code: info.code || null, sanctions: info.sanctions || null, color: '', note: '', alias: ''};
  FC.nodes.set(id, n); return n;
}
function fcInfo(net, address) {
  for (const d of FC.cache.values()) if (d.network === net && d.node_info && d.node_info[address]) return d.node_info[address];
  return {};
}
function fcAddTransfers(list, parentId) {
  const p = FC.nodes.get(parentId); let added = 0;
  for (const raw of list) {
    const t = {...raw, net: raw.net || p.net};
    if (!t.from_address || !t.to_address || t.from_address === t.to_address) continue;
    const k = fcKey(t); if (FC.tx.has(k)) continue;
    const other = t.to_address === p.address ? t.from_address : t.from_address === p.address ? t.to_address : null;
    if (other) fcEnsureNode(t.net, other, p, t.to_address === p.address ? 'in' : 'out');
    else { fcEnsureNode(t.net, t.from_address, p, 'in'); fcEnsureNode(t.net, t.to_address, p, 'out'); }
    FC.tx.set(k, fcTransfer(t.net, t)); added++;
  }
  return added;
}
// EVM addresses are case-insensitive, but sources mix checksum and lower case; compare them in one form so a
// wallet's transfers always connect to its node (production: 94 transfers showed "0 in / 0 out").
const FC_EVM_RE = /^0x[0-9a-fA-F]{40}$/;
const fcAddr = a => (typeof a === 'string' && FC_EVM_RE.test(a) ? a.toLowerCase() : a);
function fcNormalise(d) {
  if (!d) return d;
  d.address = fcAddr(d.address);
  for (const t of d.transfers || []) { t.from_address = fcAddr(t.from_address); t.to_address = fcAddr(t.to_address); }
  for (const c of d.counterparties || []) c.address = fcAddr(c.address);
  if (d.node_info) d.node_info = Object.fromEntries(Object.entries(d.node_info).map(([a, v]) => [fcAddr(a), v]));
  return d;
}
async function fcLoad(id, more) {
  const c = FC.cache.get(id); const [net, address] = splitId(id);
  if (c && !more) return c;
  if (c && more && !c.next_cursor) return c;
  const q = more && c ? '?cursor=' + encodeURIComponent(c.next_cursor) : '';
  setFcStatus('Retrieving transfers for ' + short(address) + '…');
  const d = fcNormalise(await api(`/api/v1/intel/flow/${net}/${encodeURIComponent(address)}${q}`));
  if (c && more) { c.transfers = c.transfers.concat(fcTwins(d.transfers, c.transfers)); c.next_cursor = d.next_cursor; Object.assign(c.node_info, d.node_info); c.spam_hidden = (c.spam_hidden || 0) + (d.spam_hidden || 0); c.pages++; }
  else FC.cache.set(id, {...d, transfers: fcTwins(d.transfers), pages: 1});
  const n = FC.nodes.get(id); if (n) { n.labels = d.labels; n.sanctions = d.sanctions; n.code = ((d.node_info || {})[n.address] || n).code || null; }
  for (const [a, info] of Object.entries(d.node_info || {})) { const m = FC.nodes.get(nid(net, a)); if (m) { m.labels = info.labels; m.sanctions = info.sanctions; m.code = info.code || null; } }
  setFcStatus(''); return FC.cache.get(id);
}

// ------------------------------------------------------------------ filters & edges
function fcRiskOk(t, risk, nodeOf = id => FC.nodes.get(id)) {
  if (!risk) return true;
  const ends = [nodeOf(tFrom(t)), nodeOf(tTo(t))].filter(Boolean);
  if (risk === 'flagged') return ends.some(n => ['bad', 'risk'].includes(fcNodeClass(n)));
  if (risk === 'labelled') return ends.some(n => fcNodeClass(n) !== '' || fcIsBridge(n));
  return true;
}
// The Show filters as one test, for what is drawn and for what an expansion may pick.
function fcShowFilter(nodeOf) {
  const asset = $('fcAsset').value, min = parseFloat($('fcMin').value), from = $('fcFrom').value, to = $('fcTo').value;
  const netF = $('fcNetFilter') ? $('fcNetFilter').value : '', risk = $('fcRisk') ? $('fcRisk').value : '';
  const noZero = $('fcNoZero') ? $('fcNoZero').checked : false;
  return t => (!asset || t.asset === asset) && (isNaN(min) || fcNum(t.amount) >= min) && (!noZero || fcNum(t.amount) > 0) &&
    (!from || (t.timestamp || '') >= from) && (!to || (t.timestamp || '').slice(0, 10) <= to) && (!netF || tNet(t) === netF) &&
    fcRiskOk(t, risk, nodeOf);
}
function fcVisibleTx() {
  const pass = fcShowFilter();
  return [...FC.tx.values()].filter(t => !FC.hidden.has(tFrom(t)) && !FC.hidden.has(tTo(t)) && pass(t));
}
// Collapsed branches: addresses that can only be reached from the root through a collapsed address are hidden.
function fcComputeHidden() {
  FC.hidden = new Set(); if (!FC.collapsed.size || !FC.seed) return;
  const adj = new Map(), add = (a, b) => { (adj.get(a) || adj.set(a, []).get(a)).push(b); (adj.get(b) || adj.set(b, []).get(b)).push(a); };
  FC.tx.forEach(t => add(tFrom(t), tTo(t))); FC.links.forEach(l => add(l.from, l.to));
  const reach = block => { const seen = new Set([FC.seed]), q = [FC.seed];
    while (q.length) { const a = q.shift(); if (block && FC.collapsed.has(a) && a !== FC.seed) continue;
      for (const b of adj.get(a) || []) if (!seen.has(b)) { seen.add(b); q.push(b); } } return seen; };
  const all = reach(false), open = reach(true);
  all.forEach(a => { if (!open.has(a)) FC.hidden.add(a); });
  FC.collapsed.forEach(a => FC.hidden.delete(a));
}
// Normalize the trace (from/to), wallet and transaction (from_address/to_address)
// responses without discarding provenance or a valid zero block.
function fcTransfer(net, row, parent = {}) {
  return {
    net, tx_hash: row.tx_hash || parent.tx_hash,
    from_address: fcAddr(row.from_address ?? row.from), to_address: fcAddr(row.to_address ?? row.to),
    amount: row.amount, asset: row.asset, contract: row.contract,
    timestamp: row.timestamp || parent.timestamp,
    block: row.block ?? row.block_number ?? parent.block ?? parent.block_number,
    source: row.source || parent.source, retrieved_at: row.retrieved_at || parent.retrieved_at,
    status: row.status || parent.status,
    ...(row.position ? {position: row.position} : {}), ...(row.twin ? {twin: row.twin} : {}), ...(row.block_hash ? {block_hash: row.block_hash} : {})
  };
}
function fcEvidenceGaps(t) {
  const gaps = [];
  if (t.imported) gaps.push('import requires independent verification');
  if (typeof t.tx_hash !== 'string' || !t.tx_hash.trim()) gaps.push('missing transaction hash');
  const source = typeof t.source === 'string' ? t.source.trim() : '';
  if (!source || /^(unknown|unverified)$/i.test(source)) gaps.push('missing source');
  if (!t.timestamp || !Number.isFinite(Date.parse(t.timestamp))) gaps.push('missing or invalid transfer time');
  if (!t.retrieved_at || !Number.isFinite(Date.parse(t.retrieved_at))) gaps.push('missing or invalid retrieval time');
  if (!t.asset || t.amount == null || !String(t.amount).trim()) gaps.push('missing asset or amount');
  if (/^(failed|reverted|pending|unverified)$/i.test(t.status)) gaps.push('transaction status: ' + t.status);
  if (t.chain_check) gaps.push(globalThis.chainCheck ? globalThis.chainCheck.say(t.chain_check) : 'transaction is no longer in the block in which it was read');
  return gaps;
}
function fcEdges() {
  const m = new Map();
  for (const t of fcVisibleTx()) {
    const f = tFrom(t), to = tTo(t), k = f + '>' + to;
    const e = m.get(k) || m.set(k, {key: k, from: f, to, assets: {}, txs: []}).get(k);
    const a = e.assets[t.asset] || (e.assets[t.asset] = {sum: 0, count: 0}); a.sum += fcNum(t.amount); a.count++; e.txs.push(t);
  }
  return [...m.values()];
}
function fcSym(net) { return ((NET_BY[net] || {}).symbol || net || '').slice(0, 4); }
function fcCurve(a, b, off) {
  let sx, ex; const fwd = b.x >= a.x, same = Math.abs(b.x - a.x) < FC_W;
  if (same) { sx = a.x + FC_W / 2; ex = b.x + FC_W / 2; } else { sx = a.x + (fwd ? FC_W / 2 : -FC_W / 2); ex = b.x + (fwd ? -FC_W / 2 : FC_W / 2); }
  const sy = a.y + off, ey = b.y + off;
  const c1 = same ? sx + 90 : sx + (ex - sx) * 0.5, c2 = same ? ex + 90 : ex - (ex - sx) * 0.5;
  return {sx, sy, ex, ey, c1, c2, same, d: `M${sx},${sy} C${c1},${sy + off} ${c2},${ey + off} ${ex},${ey}`};
}
const bez = (t, p0, p1, p2, p3) => (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3;

// Compare only direct transfer adjacency already loaded on the canvas. Network-qualified
// IDs keep equal-looking addresses on different chains distinct.
function fcCompareEvidence(selectedIds, transfers, addressId) {
  const selected = new Set(selectedIds);
  if (selected.size < 2 || typeof addressId !== 'function') return [];
  const byCounterparty = new Map();
  for (const tx of transfers || []) {
    const network = tx.net || tx.network;
    if (!network || !tx.from_address || !tx.to_address) continue;
    const from = addressId(network, tx.from_address), to = addressId(network, tx.to_address);
    if (from === to) continue;
    const endpoints = [[from, to], [to, from]];
    for (const [wallet, counterparty] of endpoints) {
      if (!selected.has(wallet) || selected.has(counterparty)) continue;
      let group = byCounterparty.get(counterparty);
      if (!group) byCounterparty.set(counterparty, group = new Map());
      let records = group.get(wallet);
      if (!records) group.set(wallet, records = []);
      records.push({
        network, wallet_id: wallet, counterparty_id: counterparty, direction: wallet === from ? 'outgoing' : 'incoming',
        from_address: tx.from_address, to_address: tx.to_address,
        tx_hash: tx.tx_hash || null, asset: tx.asset || null, amount: tx.amount ?? null,
        timestamp: tx.timestamp || null, source: tx.source || null, retrieved_at: tx.retrieved_at || null
      });
    }
  }
  return [...byCounterparty.entries()]
    .map(([counterparty_id, wallets]) => ({
      counterparty_id, wallet_ids: [...wallets.keys()],
      evidence: [...wallets.values()].flat()
    }))
    .filter(group => group.wallet_ids.length >= 2)
    .sort((a, b) => b.wallet_ids.length - a.wallet_ids.length || a.counterparty_id.localeCompare(b.counterparty_id));
}

// ------------------------------------------------------------------ render
// Index occupied rectangles once per render, including labels placed earlier.
function fcCaptionLayout(nodes) {
  const cells = new Map();
  function buckets(x, y, w, h) {
    const keys = [];
    if (!Number.isSafeInteger(Math.floor(x)) || !Number.isSafeInteger(Math.floor(y))) return keys;
    for (let i = Math.floor((x - w / 2) / FC_W); i <= Math.floor((x + w / 2) / FC_W); i++)
      for (let j = Math.floor((y - h / 2) / FC_H); j <= Math.floor((y + h / 2) / FC_H); j++)
        keys.push(i + ',' + j);
    return keys;
  }
  function reserve(x, y, w, h) {
    for (const key of buckets(x, y, w, h)) {
      if (!cells.has(key)) cells.set(key, []);
      cells.get(key).push({x, y, w, h});
    }
  }
  for (const n of nodes) if (n) reserve(n.x, n.y, FC_W, FC_H);
  return function caption(x, y, full, compact) {
    for (const text of [full, compact]) {
      const w = text.length * 6.1 + 14;
      if (w > 330) continue;
      if (buckets(x, y, w + 8, 28).some(key => cells.get(key)?.some(r =>
        Math.abs(x - r.x) < (w + 8 + r.w) / 2 && Math.abs(y - r.y) < (28 + r.h) / 2))) continue;
      reserve(x, y, w, 20);
      return `<rect class="lb" x="${x - w / 2}" y="${y - 10}" width="${w}" height="19"></rect><text x="${x}" y="${y + 3.5}" text-anchor="middle">${escapeHtml(text)}</text>`;
    }
    return '';
  };
}

// While addresses are dragged only they and their lines move, at most once per frame. Everything is drawn again when they are let go.
let fcDragFrame = 0;
function fcRenderDrag(ids) {
  fcDragFrame = fcDragFrame || requestAnimationFrame(() => { fcDragFrame = 0; fcMoveDrawn(ids); });
}
function fcMoveDrawn(ids) {
  for (const g of $('fcNodes').children) if (ids.has(g.dataset.node)) { const n = FC.nodes.get(g.dataset.node); if (n) g.setAttribute('transform', `translate(${n.x},${n.y})`); }
  const drawn = new Set(Array.from($('fcEdges').children, g => g.dataset.edge));
  for (const g of $('fcEdges').children) {
    const key = g.dataset.edge, l = key.startsWith('link:') ? FC.links[Number(key.slice(5))] : null, [from, to] = l ? [l.from, l.to] : key.split('>');
    if (!ids.has(from) && !ids.has(to)) continue;
    const a = FC.nodes.get(from), b = FC.nodes.get(to);
    if (!a || !b) continue;
    const c = fcCurve(a, b, !l && drawn.has(to + '>' + from) ? (from < to ? -12 : 12) : 0);
    for (const part of g.children) if (part.tagName === 'path') part.setAttribute('d', c.d); else if (part.tagName !== 'title') part.style.display = 'none';
  }
}
// On a large canvas only the addresses and lines within one screen around the view are put in the page (S12.20.04): with 2,000 addresses at 100 %
// the browser otherwise lays out and repaints every card on each pan or drag step. Every address stays reachable: "Go to address" (#fcJump) lists
// all of them, Find and the transfer table move the view to one, and the root, the selection and the focused element are always drawn. The view
// is drawn again when the screen leaves the drawn area, or when zooming in leaves less than half of the drawn addresses near the screen.
// Exports, 3D, GraphML and the counts use the whole graph (FC.visible), never only what is drawn.
const FC_CULL_MIN = 300;
function fcScreenBox() {
  const wrap = $('fcWrap'), w = wrap ? wrap.clientWidth : 0, h = wrap ? wrap.clientHeight : 0, k = FC.view.k;
  if (!w || !h || !(k > 0)) return null;
  return {x0: -FC.view.x / k, y0: -FC.view.y / k, w: w / k, h: h / k};
}
// The area drawn: the screen and one screen on each side, or null when everything is drawn.
function fcDrawWindow(count) {
  const s = fcScreenBox();
  if (count <= FC_CULL_MIN || !s) return null;
  return {x0: s.x0 - s.w, y0: s.y0 - s.h, x1: s.x0 + 2 * s.w, y1: s.y0 + 2 * s.h};
}
const fcNodeIn = (n, win) => n.x + FC_W / 2 >= win.x0 && n.x - FC_W / 2 <= win.x1 && n.y + FC_H / 2 >= win.y0 && n.y - FC_H / 2 <= win.y1;
// A cubic curve lies inside the box of its four points.
function fcCurveIn(c, off, win) {
  const xs = [c.sx, c.ex, c.c1, c.c2], ys = [c.sy, c.ey, c.sy + off, c.ey + off];
  return Math.max(...xs) >= win.x0 && Math.min(...xs) <= win.x1 && Math.max(...ys) >= win.y0 && Math.min(...ys) <= win.y1;
}
// Whether the drawing has to be made again for the present view.
function fcNeedsDraw() {
  const win = FC.drawWin; if (!win) return false;
  const s = fcScreenBox(); if (!s) return false;
  if (s.x0 < win.x0 || s.y0 < win.y0 || s.x0 + s.w > win.x1 || s.y0 + s.h > win.y1) return true;
  const next = fcDrawWindow(FC.visible ? FC.visible.size : 0); if (!next) return true;
  let near = 0;
  for (const id of FC.visible) { const n = FC.nodes.get(id); if (n && fcNodeIn(n, next)) near++; }
  return near < FC.drawnCount / 2;
}
function fcEnsureDrawn() { if (fcNeedsDraw()) { fcDrawGraph(); $('fcStats').textContent = (FC.statsBase || '') + fcDrawnNote(); } }
let fcViewFrame = 0;
function fcQueueDraw() { fcViewFrame = fcViewFrame || requestAnimationFrame(() => { fcViewFrame = 0; fcEnsureDrawn(); }); }
function fcDrawnNote() {
  return FC.drawWin && FC.visible && FC.drawnCount < FC.visible.size ? ` · ${FC.drawnCount} drawn near the screen; move the view or use "Go to address" for the others` : '';
}
// Keyboard path to every address, including those not drawn now: move the view to it, open its evidence and focus it on the canvas.
function fcGoTo(id) {
  const n = FC.nodes.get(id); if (!n) return;
  FC.view.x = $('fcWrap').clientWidth / 2 - n.x * FC.view.k; FC.view.y = $('fcWrap').clientHeight / 2 - n.y * FC.view.k; fcApplyView();
  fcSelectNode(id); fcRestoreGraphFocus(id, null);
}
function fcFillJump() {
  const sel = $('fcJump'); if (!sel || sel.dataset.filled === '1') return;
  const ids = [...(FC.visible || [])].filter(id => FC.nodes.has(id)), title = id => fcTitle(FC.nodes.get(id));
  ids.sort((a, b) => (a === FC.seed ? -1 : b === FC.seed ? 1 : title(a).localeCompare(title(b))));
  sel.innerHTML = `<option value="">Go to address (${ids.length})</option>` + ids.map(id => { const n = FC.nodes.get(id);
    return `<option value="${escapeHtml(id)}">${escapeHtml((id === FC.seed ? 'Root · ' : '') + fcTitle(n) + ' · ' + netName(n.net) + (fcTitle(n) === short(n.address) ? '' : ' · ' + short(n.address)))}</option>`; }).join('');
  sel.dataset.filled = '1';
}
function fcRender() {
  FC.miniStale = true;
  fcComputeHidden();
  fcRefreshAssets();
  const visibleNodes = fcDrawGraph();
  if (typeof fcAfterRender === 'function') fcAfterRender(visibleNodes);
  if ($('fcJump')) $('fcJump').dataset.filled = '';
  $('fcEmpty').classList.toggle('hidden', FC.nodes.size > 0);
  fcApplyView(); fcRenderTable(); fcRenderComparePicker();
  const bad = [...FC.nodes.values()].filter(n => fcNodeClass(n) === 'bad').length, nets = new Set([...FC.nodes.values()].map(n => n.net));
  const shownTx = fcVisibleTx().length;
  FC.statsBase = FC.nodes.size ? `${[...nets].map(netName).join(' + ')} · ${visibleNodes.size} addresses · ${shownTx} transfers` + (FC.tx.size > shownTx ? ` (${FC.tx.size - shownTx} hidden by filters or collapsed branches)` : '') + (FC.links.length ? ` · ${FC.links.length} bridge link(s)` : '') + (bad ? ` · ${bad} sanctioned` : '') : '';
  $('fcStats').textContent = FC.statsBase + (FC.nodes.size ? fcDrawnNote() : '');
}
// Draws the addresses and lines (only those near the screen on a large canvas) and returns every address the filters leave on the canvas.
function fcDrawGraph() {
  const focus = document.activeElement?.closest('#fcSvg [data-node], #fcSvg [data-edge]');
  const edges = fcEdges(), visibleNodes = new Set([FC.seed]);
  edges.forEach(e => { visibleNodes.add(e.from); visibleNodes.add(e.to); });
  FC.links.forEach(l => { visibleNodes.add(l.from); visibleNodes.add(l.to); });
  FC.nodes.forEach((n, a) => { if ((n.pinned || n.note || n.alias) && !FC.hidden.has(a)) visibleNodes.add(a); });
  // Intelligent highlighting: top 10% of edges by value (per asset) or by transfer count.
  const hot = new Set();
  if (FC.hlMode === 'value' || FC.hlMode === 'freq') {
    const score = e => FC.hlMode === 'freq' ? [['*', e.txs.length]] : Object.entries(e.assets).map(([s, v]) => [s, v.sum]);
    const per = new Map(); edges.forEach(e => score(e).forEach(([s, v]) => (per.get(s) || per.set(s, []).get(s)).push(v)));
    const cut = new Map([...per].map(([s, vs]) => { vs.sort((x, y) => y - x); return [s, vs[Math.max(0, Math.ceil(vs.length * 0.1) - 1)]]; }));
    edges.forEach(e => { if (score(e).some(([s, v]) => v > 0 && v >= cut.get(s))) hot.add(e.key); });
  }
  const maxCount = Math.max(1, ...edges.map(e => e.txs.length)), keys = new Set(edges.map(e => e.key)), deg = new Map();
  edges.forEach(e => { deg.set(e.from, (deg.get(e.from) || 0) + 1); deg.set(e.to, (deg.get(e.to) || 0) + 1); });
  const order = fcEdgeOrder(edges);
  const win = fcDrawWindow(visibleNodes.size), drawn = new Set();
  if (win) {
    const keep = [FC.seed, FC.sel, ...FC.multi, focus?.dataset.node];
    for (const key of [FC.selEdge, focus?.dataset.edge]) {
      if (!key) continue;
      const l = key.startsWith('link:') ? FC.links[Number(key.slice(5))] : null;
      keep.push(...(l ? [l.from, l.to] : key.split('>')));
    }
    for (const id of visibleNodes) { const n = FC.nodes.get(id); if (n && fcNodeIn(n, win)) drawn.add(id); }
    for (const id of keep) if (id && visibleNodes.has(id)) drawn.add(id);
  } else visibleNodes.forEach(id => drawn.add(id));
  FC.drawWin = win; FC.drawnCount = drawn.size;
  // A line is drawn when one of its addresses is drawn or when it crosses the drawn area.
  const lineShown = (e, c, off) => !win || drawn.has(e.from) || drawn.has(e.to) || fcCurveIn(c, off, win);
  const caption = fcCaptionLayout(Array.from(drawn, id => FC.nodes.get(id)));
  let es = '';
  for (const e of edges) {
    const a = FC.nodes.get(e.from), b = FC.nodes.get(e.to); if (!a || !b) continue;
    const rev = keys.has(e.to + '>' + e.from), off = rev ? (e.from < e.to ? -12 : 12) : 0;
    const c = fcCurve(a, b, off);
    if (!lineShown(e, c, off)) continue;
    const w = 1.4 + 4.2 * Math.log10(1 + e.txs.length) / Math.log10(1 + maxCount);
    // Put the label on the side away from the busier address so labels do not pile up at hubs.
    const t = c.same ? 0.5 : (deg.get(e.from) || 0) >= (deg.get(e.to) || 0) ? 0.72 : 0.28;
    const mx = bez(t, c.sx, c.c1, c.c2, c.ex), my = bez(t, c.sy, c.sy + off, c.ey + off, c.ey);
    const parts = Object.entries(e.assets).sort((x, y) => y[1].count - x[1].count);
    const first = fcFirstTime(e);
    const label = `#${order.get(e.key) || '?'} · ` + parts.slice(0, 2).map(([s, v]) => `${fcAmt(v.sum)} ${s}`).join(' + ') + (parts.length > 2 ? ` +${parts.length - 2}` : '') + ` · ${e.txs.length} tx` + (first ? ` · ${first.slice(0, 10)}` : '');
    const compact = `#${order.get(e.key) || '?'} · ${e.txs.length} tx`;
    let hl = FC.hl ? (FC.hl.edges.has(e.key) ? 'hl' : FC.hl.seen?.has(e.key) ? '' : 'fc-dim') : '';
    if (!FC.hl && FC.hlMode === 'risk') hl = [a, b].some(n => ['bad', 'risk'].includes(fcNodeClass(n))) ? 'hot' : 'fc-dim';
    if (!FC.hl && hot.size) hl = hot.has(e.key) ? 'hot' : 'fc-dim';
    const gaps = e.txs.some(tx => fcEvidenceGaps(tx).length > 0);
    const name = `${gaps ? 'Includes unverified records' : 'Observed'} · Transfers from ${fcTitle(a)} to ${fcTitle(b)}: ${label}`;
    es += `<g class="fce ${hl} ${FC.selEdge === e.key ? 'sel' : ''}" data-edge="${escapeHtml(e.key)}" role="button" tabindex="0" aria-controls="fcPanel" aria-label="${escapeHtml(name)}"><title>${escapeHtml(name)}</title><path class="ln" ${gaps ? 'stroke-dasharray="4 4"' : ''} d="${c.d}" stroke-width="${w.toFixed(1)}" marker-end="url(#fcArrow)"></path><path class="hit" d="${c.d}"></path>` +
      (caption(mx, my, label, compact) || (c.same ? '' : caption(bez(0.5, c.sx, c.c1, c.c2, c.ex),
        bez(0.5, c.sy, c.sy + off, c.ey + off, c.ey), label, compact))) + '</g>';
  }
  FC.links.forEach((l, i) => {
    const a = FC.nodes.get(l.from), b = FC.nodes.get(l.to); if (!a || !b) return;
    const c = fcCurve(a, b, 0), mx = bez(0.5, c.sx, c.c1, c.c2, c.ex), my = bez(0.5, c.sy, c.sy, c.ey, c.ey);
    if (!lineShown(l, c, 0)) return;
    const label = `Bridge → ${netName(b.net)} · ${l.confidence}`;
    const name = `${fcBridgeState(l)} bridge correlation from ${fcTitle(a)} to ${fcTitle(b)}: ${l.confidence}`;
    es += `<g class="fce fcl ${FC.selEdge === 'link:' + i ? 'sel' : ''}" data-edge="link:${i}" role="button" tabindex="0" aria-controls="fcPanel" aria-label="${escapeHtml(name)}"><title>${escapeHtml(name)}</title><path class="ln" d="${c.d}" stroke-width="2.4" marker-end="url(#fcArrow)"></path><path class="hit" d="${c.d}"></path>` +
      caption(mx, my, label, 'Bridge') + '</g>';
  });
  let ns = '';
  FC.nodes.forEach((n, a) => {
    if (!drawn.has(a)) return;
    const cls = ['fcn', a === FC.seed ? 'seed' : '', fcNodeClass(n), fcIsBridge(n) ? 'bridge' : '', FC.sel === a ? 'sel' : '', FC.multi.has(a) ? 'msel' : '',
      FC.hl ? (FC.hl.nodes.has(a) ? 'hl' : FC.hl.seen?.has(a) ? '' : 'fc-dim') : (!FC.hl && FC.hlMode === 'risk' && !['bad', 'risk'].includes(fcNodeClass(n)) && a !== FC.seed ? 'fc-dim' : '')].join(' ');
    const fill = n.color ? ` style="fill:${escapeHtml(n.color)}"` : '';
    const sub = (n.alias || (n.labels || []).length) ? short(n.address) : (n.sanctions && !/No match|Insufficient/.test(n.sanctions) ? n.sanctions : n.code ? `${n.code.title} · ${netName(n.net)}` : netName(n.net));
    const name = `${fcTitle(n)} · ${netName(n.net)} · ${n.address}`;
    ns += `<g class="${cls}" data-node="${escapeHtml(a)}" role="button" tabindex="0" aria-controls="fcPanel" aria-label="${escapeHtml(name)}" transform="translate(${n.x},${n.y})"><rect class="card" x="${-FC_W / 2}" y="${-FC_H / 2}" width="${FC_W}" height="${FC_H}" rx="11"${fill}></rect>` +
      `<circle cx="${-FC_W / 2 + 20}" cy="0" r="12" fill="${n.net === FC.net ? '#f2b544' : '#c79bff'}"></circle><text class="sym" x="${-FC_W / 2 + 20}" y="3" text-anchor="middle">${escapeHtml(fcSym(n.net))}</text>` +
      `<text class="t1" x="${-FC_W / 2 + 40}" y="-4">${escapeHtml(fcTitle(n).slice(0, 22))}</text><text class="t2" x="${-FC_W / 2 + 40}" y="13">${escapeHtml(String(sub).slice(0, 26))}</text>` +
      (fcNodeClass(n) === 'bad' ? `<text class="flag" x="${FC_W / 2 - 16}" y="-6">⚠</text>` : fcIsBridge(n) ? `<text class="flag br" x="${FC_W / 2 - 18}" y="-6">⇄</text>` : '') + (n.note ? `<text class="note" x="${FC_W / 2 - 16}" y="16">✎</text>` : '') + (FC.collapsed.has(a) ? `<text class="col" x="${FC_W / 2 - 4}" y="4" text-anchor="end" transform="translate(16,0)">⊕</text>` : '') +
      `<title>${escapeHtml(netName(n.net) + ': ' + n.address + (n.sanctions ? '\nSanctions: ' + n.sanctions : '') + (n.code ? '\nContract type: ' + n.code.title : '') + (n.labels || []).map(l => '\n' + l.label + ' (' + l.source + ')').join('') + (n.note ? '\nNote: ' + n.note : ''))}</title></g>`;
  });
  $('fcEdges').innerHTML = es; $('fcNodes').innerHTML = ns + fcMemosSvg();
  if (focus) fcRestoreGraphFocus(focus.dataset.node, focus.dataset.edge);
  FC.visible = visibleNodes;
  return visibleNodes;
}
function fcApplyView() { $('fcVp').setAttribute('transform', `translate(${FC.view.x},${FC.view.y}) scale(${FC.view.k})`); $('fcSvg').classList.toggle('fc-far', FC.view.k < FC_FAR_ZOOM); if (typeof fcMinimap === 'function') fcMinimap(); if ($('fcZoomPct')) $('fcZoomPct').textContent = Math.round(FC.view.k * 100) + '%'; if (FC.drawWin) fcQueueDraw(); }
function fcFit() {
  if (!FC.nodes.size) return; const ns = [...FC.nodes.values()], w = $('fcWrap').clientWidth, h = $('fcWrap').clientHeight;
  const minx = Math.min(...ns.map(n => n.x)) - FC_W, maxx = Math.max(...ns.map(n => n.x)) + FC_W, miny = Math.min(...ns.map(n => n.y)) - FC_H * 1.5, maxy = Math.max(...ns.map(n => n.y)) + FC_H * 1.5;
  const k = Math.min(1.25, w / (maxx - minx), h / (maxy - miny)); FC.view = {k, x: w / 2 - k * (minx + maxx) / 2, y: h / 2 - k * (miny + maxy) / 2}; FC.fitted = {...FC.view}; fcApplyView();
}
function fcLayout() {
  if (!FC.seed) return; fcPush();
  const col = new Map([[FC.seed, 0]]), adj = new Map();
  const link = (a, b) => { (adj.get(a) || adj.set(a, []).get(a)).push([b, 1]); (adj.get(b) || adj.set(b, []).get(b)).push([a, -1]); };
  for (const t of FC.tx.values()) link(tFrom(t), tTo(t));
  FC.links.forEach(l => link(l.from, l.to));
  const q = [FC.seed];
  while (q.length) { const a = q.shift(); for (const [b, d] of adj.get(a) || []) if (!col.has(b)) { col.set(b, col.get(a) + d); q.push(b); } }
  const cols = new Map();
  FC.nodes.forEach((n, a) => { const c = col.has(a) ? col.get(a) : Math.round(n.x / FC_COL); (cols.get(c) || cols.set(c, []).get(c)).push(n); });
  cols.forEach((list, c) => { list.sort((p, r) => p.y - r.y); list.forEach((n, i) => { n.x = c * FC_COL; n.y = (i - (list.length - 1) / 2) * FC_ROW; }); });
  fcRender(); fcFit();
}
function setFcStatus(t) { $('fcBusy').textContent = t; $('fcBusy').classList.toggle('hidden', !t); }
function fcRefreshAssets() {
  const cur = $('fcAsset').value, assets = [...new Set([...FC.tx.values()].map(t => t.asset))].sort();
  $('fcAsset').innerHTML = '<option value="">All assets</option>' + assets.map(a => `<option ${a === cur ? 'selected' : ''}>${escapeHtml(a)}</option>`).join('');
}
function fcRenderTable() {
  $('fcListTitle').textContent = FC.timeline ? 'Timeline (oldest first)' : 'Transfers on canvas';
  if (FC.timeline) return fcRenderTimeline();
  const rows = fcVisibleTx().sort((a, b) => String(b.timestamp || '').localeCompare(String(a.timestamp || ''))).slice(0, 500);
  const cell = (net, addr) => { const id = nid(net, addr); return `<button type="button" class="link mono" data-fcfocus="${escapeHtml(id)}">${escapeHtml(fcTitle(FC.nodes.get(id) || {address: addr}))}</button>`; };
  $('fcTransfers').innerHTML = rows.length ? table(['Time', 'Network', 'From', 'To', 'Amount', 'Asset', 'Transaction'], rows.map(t => [escapeHtml(fmtTime(t.timestamp)), escapeHtml(netName(tNet(t))),
    cell(tNet(t), t.from_address), cell(tNet(t), t.to_address), escapeHtml(t.amount), escapeHtml(t.asset), txLink(tNet(t), t.tx_hash)])) : '';
}

function fcRenderTimeline() {
  const rows = fcVisibleTx().sort((a, b) => String(a.timestamp || '').localeCompare(String(b.timestamp || '')));
  let day = '', html = '';
  const nm = (net, addr) => { const id = nid(net, addr); return `<button type="button" class="link mono" data-fcfocus="${escapeHtml(id)}">${escapeHtml(fcTitle(FC.nodes.get(id) || {address: addr}))}</button>`; };
  for (const t of rows) {
    const d = (t.timestamp || 'Unknown date').slice(0, 10);
    if (d !== day) { day = d; html += `<div class="fc-day">${escapeHtml(d)}</div>`; }
    html += `<div class="fc-step"><span class="hint">${escapeHtml((t.timestamp || '').slice(11, 16))}</span><span>${nm(tNet(t), t.from_address)} → ${nm(tNet(t), t.to_address)} <b>${escapeHtml(fcAmt(fcNum(t.amount)) + ' ' + t.asset)}</b> <small class="hint">${escapeHtml(netName(tNet(t)))}</small></span><span>${txLink(tNet(t), t.tx_hash)}</span></div>`;
  }
  FC.links.forEach(l => { html += `<div class="fc-step" style="border-color:#b18cff"><span class="hint">bridge</span><span>${escapeHtml(netName(l.source_network))} → ${escapeHtml(netName(l.dest_network))} · ${escapeHtml(l.confidence)}</span><span>${txLink(l.dest_network, l.dest_tx)}</span></div>`; });
  $('fcTransfers').innerHTML = html || '<p class="hint">No transfers on the canvas yet.</p>';
}
// Shortest path between two canvas addresses over the edges currently on the canvas (directed first, then either direction).
function fcCanvasPath(fromId, toId) {
  const edges = fcEdges().map(e => [e.from, e.to, e.key]).concat(FC.links.map((l, i) => [l.from, l.to, 'link:' + i]));
  for (const directed of [true, false]) {
    const prev = new Map([[fromId, null]]), q = [fromId];
    while (q.length) {
      const a = q.shift(); if (a === toId) break;
      for (const [f, t, k] of edges) {
        const next = f === a ? t : (!directed && t === a ? f : null);
        if (next && !prev.has(next)) { prev.set(next, [a, k]); q.push(next); }
      }
    }
    if (prev.has(toId)) { const nodes = new Set([toId]), keys = new Set(); let c = toId;
      while (prev.get(c)) { const [p, k] = prev.get(c); nodes.add(p); keys.add(k); c = p; }
      return {nodes, edges: keys, directed}; }
  }
  return null;
}
function fcHighlightPath(toId) {
  const r = fcCanvasPath(FC.seed, toId);
  if (!r) { FC.hl = null; fcRender(); return notify('No path between the root and this address on the canvas. Try "Search path (auto)".', 'error'); }
  FC.hl = r; fcRender(); notify(`Path: ${r.nodes.size - 1} hop(s)${r.directed ? '' : ' (ignoring direction)'} — press Esc to clear`, 'success');
}
async function fcSearchPath(target) {
  const root = FC.nodes.get(FC.seed); if (!root) return;
  setFcStatus('Searching for a path (up to 4 hops)…');
  const body = {network: root.net, seed: root.address, target, direction: 'forward', max_hops: 4, max_addresses: 60};
  let r = await api('/api/v1/intel/trace', {method: 'POST', body: JSON.stringify(body)});
  if (!r.target_found) { body.direction = 'backward'; r = await api('/api/v1/intel/trace', {method: 'POST', body: JSON.stringify(body)}); }
  setFcStatus('');
  if (!r.target_found) return notify(r.target_connection ? r.target_connection.reason : `No path found within 4 hops in either direction (${r.nodes?.length || 0} addresses explored). A missing path is not proof that none exists.`, 'error');
  const path = r.path_to_target, edges = fcTwins(r.edges || []); fcPush();
  for (let i = 0; i < path.length - 1; i++) {
    const a = path[i], b = path[i + 1];
    edges.filter(e => (e.from === a && e.to === b) || (e.from === b && e.to === a)).forEach(e => {
      const t = fcTransfer(root.net, e);
      const pa = FC.nodes.get(nid(root.net, a)); fcEnsureNode(root.net, e.from, pa, e.from === b ? 'in' : 'out'); fcEnsureNode(root.net, e.to, pa, e.to === b ? 'out' : 'in'); FC.tx.set(fcKey(t), t);
    });
  }
  fcLayout(); fcHighlightPath(nid(root.net, path[path.length - 1]));
}

// ------------------------------------------------------------------ side panel
function fcRestoreGraphFocus(node, edge) {
  const kind = node ? 'node' : 'edge', id = node || edge;
  const target = [...$('fcSvg').querySelectorAll(`[data-${kind}]`)].find(el => el.dataset[kind] === id);
  (target || $('fcFind')).focus();
}
function fcToggleDrawer(open) {
  const wrap = $('fcWrap'), width = wrap.clientWidth;
  $('fcPanel').classList.toggle('hidden', !open);
  const next = wrap.clientWidth;
  if (!width || !next || width === next) return;
  // Preserve the graph point at the centre while the drawer resizes the canvas.
  const scale = Math.min(3, Math.max(0.15, FC.view.k * next / width)) / FC.view.k;
  FC.view.x = next / 2 + (FC.view.x - width / 2) * scale;
  FC.view.y = wrap.clientHeight / 2 + (FC.view.y - wrap.clientHeight / 2) * scale;
  FC.view.k *= scale;
  fcApplyView();
}
function fcCloseEvidence() {
  const {sel, selEdge} = FC;
  FC.sel = FC.selEdge = null;
  fcToggleDrawer(false);
  fcRender();
  fcRestoreGraphFocus(sel, selEdge);
}
async function fcSelectNode(id) {
  FC.sel = id; FC.selEdge = null; fcRender(); const n = FC.nodes.get(id), a = n.address; const p = $('fcPanel'); fcToggleDrawer(true);
  const head = () => `<div class="sectionhead"><div><h2 style="font-size:15px">${escapeHtml(fcTitle(n))}</h2><small>${escapeHtml(netName(n.net))}</small><br><small class="mono">${escapeHtml(a)}</small></div><button class="btn secondary" data-fc="close">✕</button></div>
    <p><span class="${sancClass(n.sanctions)}">${escapeHtml(n.sanctions || 'Not screened yet')}</span> ${(n.labels || []).map(l => `<span class="badge b-warn" title="${escapeHtml(l.classification + ' · ' + l.source + (l.source_url ? ' · ' + l.source_url : ''))}">${escapeHtml(l.label)}</span>`).join(' ')} ${codeBadge(n.code)}</p>${n.code ? `<p class="hint">${escapeHtml(n.code.meaning)}${n.code.shared_funds ? ' The money of many people is pooled here.' : ''}</p>` : ''}`;
  p.innerHTML = head() + '<p class="hint">Retrieving transfers…</p>';
  let d; try { d = await fcLoad(id); } catch (e) { if (FC.sel === id) p.innerHTML = head() + `<div class="message error">${escapeHtml(e.message)}</div>` + fcBridgeTools(n) + fcNodeTools(n); return; }
  if (FC.sel !== id) return; fcRender();
  const matching = d.transfers.filter(t => FC.panelDir === 'all' || (FC.panelDir === 'in' ? t.to_address === a : t.from_address === a)), list = matching.slice(0, 300);
  const ins = d.transfers.filter(t => t.to_address === a).length, outs = d.transfers.filter(t => t.from_address === a).length;
  p.innerHTML = head() +
    `<div class="formrow"><input class="field" id="fcN" type="number" min="1" max="50" value="${Number(FC.expandN) || 5}" style="width:64px" title="How many counterparties" aria-label="How many counterparties to add"><button class="btn" data-fc="in">⇠ Expand in</button><button class="btn" data-fc="out">Expand out ⇢</button></div>` +
    '<p class="hint">Flagged addresses are added first, then labelled ones, then the largest totals of each token.</p>' + fcExpansionHtml(n, d) +
    `<p class="hint">${d.transfers.length} transfers retrieved (${ins} in / ${outs} out)${d.next_cursor ? ' · more available' : d.complete_history ? ' · full history' : ''}. ${escapeHtml(d.coverage_note || '')}</p>` +
    (d.next_cursor ? '<button class="btn secondary" data-fc="more">Load more history</button> ' : '') +
    `<div class="sectionhead mt"><div class="fc-tabs">${['addr', 'all', 'in', 'out'].map(x => `<button data-fcdir="${x}" class="${FC.panelDir === x ? 'on' : ''}">${x === 'addr' ? 'Addresses' : x === 'all' ? 'All' : x === 'in' ? 'Incoming' : 'Outgoing'}</button>`).join(' ')}</div>${FC.panelDir === 'addr' ? '' : '<button class="btn secondary" data-fc="addsel">Add selected</button>'}</div>` +
    (FC.panelDir === 'addr'
      ? `<input class="field" id="fcRelFind" placeholder="Filter addresses or labels" value="${escapeHtml(FC.relFilter || '')}" style="width:100%;margin:6px 0">` + fcRelatedHtml(n, d, (FC.relFilter || '').toLowerCase())
      : (
    `<label class="hint"><input type="checkbox" id="fcAll"> select all shown</label>` +
    list.map((t, i) => { const inc = t.to_address === a, cp = inc ? t.from_address : t.to_address, on = FC.tx.has(fcKey({...t, net: n.net})); const info = fcInfo(n.net, cp);
      const cpn = FC.nodes.get(nid(n.net, cp)) || {address: cp, labels: info.labels || []};
      return `<div class="fc-item ${on ? 'on' : ''}"><input type="checkbox" data-fci="${i}" ${on ? 'checked disabled' : ''}><span class="fc-dir ${inc ? 'fc-in' : 'fc-out'}">${inc ? 'IN' : 'OUT'}</span>` +
        `<span><b>${escapeHtml(fcAmt(fcNum(t.amount)))} ${escapeHtml(t.asset)}</b><br><span class="mono" title="${escapeHtml(cp || '')}">${escapeHtml(fcTitle(cpn))}</span>${/Confirmed|Potential/.test(info.sanctions || '') ? ' <span class="badge b-bad">sanctioned</span>' : ''}${(info.labels || []).some(l => l.category === 'bridge') ? ' <span class="badge b-warn">bridge</span>' : ''} ${codeBadge(info.code)}</span>` +
        `<span class="hint" style="text-align:right">${escapeHtml(t.timestamp ? new Date(t.timestamp).toLocaleDateString() : '')}<br>${txLink(n.net, t.tx_hash)}</span></div>`; }).join('') +
    (matching.length > list.length ? `<p class="hint">Showing the first ${list.length} of ${matching.length} transfers.</p>` : '') +
    (list.length ? '' : '<p class="hint">No transfers in this direction in the retrieved sample.</p>'))) +
    '<div class="mt">' + fcBridgeTools(n) + fcNodeTools(n) + '</div>';
  p.fcList = list;
}
function fcBridgeTools(n) {
  if (!fcIsBridge(n)) return '';
  const txs = [...FC.tx.values()].filter(t => tNet(t) === n.net && (t.to_address === n.address || t.from_address === n.address));
  const opts = txs.map(t => `<option value="${escapeHtml(t.tx_hash)}">${escapeHtml(short(t.tx_hash))} · ${escapeHtml(fcAmt(fcNum(t.amount)) + ' ' + t.asset)}</option>`).join('');
  return `<div class="card mt" style="padding:10px;background:#18143a;border-color:#4b3a8a"><b>⇄ Follow funds across this bridge</b>
    <p class="hint">Bridge label: ${(n.labels || []).filter(l => l.category === 'bridge').map(l => escapeHtml(l.label + ' — ' + l.source)).join('; ')}. Enter the destination transaction (from the bridge explorer or the recipient's history). AMLPro links the two sides only when bridge evidence is present; similar amounts alone never create a link.</p>
    <div class="formrow"><select class="field" id="fcBrSrc" title="Source transaction on ${escapeHtml(netName(n.net))}">${opts || '<option value="">No transfer to/from this bridge on the canvas</option>'}</select></div>
    <div class="formrow"><select class="field" id="fcBrNet">${NETS.filter(x => x.id !== n.net).map(x => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.name)}</option>`).join('')}</select><input class="field" id="fcBrTx" placeholder="Destination transaction hash" style="flex:1"></div>
    <button class="btn" data-fc="bridge">Check & add destination</button><div id="fcBrOut"></div></div>`;
}
function fcNodeTools(n) {
  return `<div class="formrow mt"><button class="btn secondary" data-investigate="${escapeHtml(n.address)}" data-net="${escapeHtml(n.net)}">Wallet profile</button><button class="btn secondary" data-fc="watch">★ Watch</button><button class="btn secondary" data-fc="copy">Copy</button><button class="btn secondary" data-fc="root">Make root</button><button class="btn secondary" data-fc="path">Path from root</button><button class="btn secondary" data-fc="pathsearch">Search path (auto)</button><button class="btn secondary" data-fc="paths">Ranked paths from root</button><button class="btn secondary" data-fc="collapse">${FC.collapsed.has(n.id) ? 'Expand branch' : 'Collapse branch'}</button><button class="btn secondary" data-fc="remove">Remove</button></div>
    <div class="mt"><small class="hint">Colour</small><br>${FC_COLOURS.map(c => `<span class="fc-sw" data-fccolor="${c}" style="background:${c || '#2a1f10'}" title="${c ? c : 'Default'}"></span>`).join('')}</div>
    <div class="mt"><input class="field" id="fcAlias" placeholder="Custom name on canvas" value="${escapeHtml(n.alias || '')}" style="width:100%"></div>
    <textarea class="field mt" id="fcNote" rows="2" placeholder="Investigator note (saved with the canvas)" style="width:100%">${escapeHtml(n.note || '')}</textarea>`;
}
async function fcFollowBridge(n) {
  const srcTx = $('fcBrSrc').value, dstNet = $('fcBrNet').value, dstTx = $('fcBrTx').value.trim();
  if (!srcTx || !dstTx) return notify('Choose the source transaction and enter the destination transaction hash', 'error');
  setFcStatus('Checking bridge evidence…');
  const r = await api('/api/v1/intel/crosschain', {method: 'POST', body: JSON.stringify({source_network: n.net, source_tx: srcTx, dest_network: dstNet, dest_tx: dstTx})});
  setFcStatus('');
  const counter = r.counter_evidence || [];
  const out = `<p><b>Correlation: ${escapeHtml(r.correlation_confidence)}</b></p>` + (r.rationale ? `<p class="hint">${escapeHtml(r.rationale)}</p>` : '') +
    table(['Check', 'Result'], r.checks.map(c => [escapeHtml(c.check), escapeHtml(c.result)])) +
    (counter.length ? `<p><b>Counter-evidence</b></p>` + table(['Type', 'Detail'], counter.map(c => [escapeHtml(c.type.replace(/_/g, ' ') + ' (' + c.severity + ')'), escapeHtml(c.detail)])) : '') +
    `<p class="hint">${escapeHtml(r.rule)} ${escapeHtml(r.limitations)}</p>`;
  if (r.correlation_confidence === 'Insufficient evidence') { $('fcBrOut').innerHTML = out; return notify('Not linked: bridge evidence is missing', 'error'); }
  fcPush();
  const recips = [...new Set(r.destination.transfers.map(t => t.to_address).filter(Boolean))];
  let first = null;
  recips.forEach((addr, i) => {
    const m = fcEnsureNode(dstNet, addr, n, 'out'); if (!first) first = m;
    FC.links.push({from: n.id, to: m.id, confidence: r.correlation_confidence, source_tx: srcTx, dest_tx: r.destination.tx, source_network: n.net,
      dest_network: dstNet, checks: r.checks, evidence: r.evidence || [], counter_evidence: counter, rationale: r.rationale || '',
      checked_at: new Date().toISOString()});
  });
  fcRender(); notify(`Linked to ${recips.length} recipient(s) on ${netName(dstNet)} (${r.correlation_confidence})`, 'success');
  if (first) fcSelectNode(first.id);
}
function fcBridgeState(l) {
  return !l.imported && l.source_tx && l.dest_tx && l.checked_at && l.checks?.length &&
    l.confidence && l.confidence !== 'Insufficient evidence' ? 'Inferred' : 'Unverified';
}
function fcEvidenceTx(net, hash) {
  if (typeof hash !== 'string' || !hash.trim()) return 'Unavailable';
  return `<button type="button" class="link mono" data-net="${escapeHtml(net)}" data-tx="${escapeHtml(hash)}" title="${escapeHtml(hash)}" aria-label="Open transaction ${escapeHtml(hash)}">${escapeHtml(short(hash))}</button>`;
}
function fcEvidenceCard(t, index) {
  const gaps = fcEvidenceGaps(t);
  const state = gaps.length ? 'Unverified' : 'Observed';
  const time = value => value && Number.isFinite(Date.parse(value)) ? fmtTime(value) : 'Unavailable';
  const fields = [
    ['Time', time(t.timestamp)], ['Block', t.block ?? t.block_number ?? 'Unavailable'],
    ['Source', t.source || 'Unavailable'], ['Retrieved', time(t.retrieved_at)]
  ];
  return `<article class="fc-evidence"><header><strong>${escapeHtml(String(t.amount ?? '—') + ' ' + (t.asset || ''))}</strong>` +
    `<span class="badge ${gaps.length ? 'b-warn' : ''}">${state}</span></header>` +
    `<dl><dt>Transaction</dt><dd>${fcEvidenceTx(tNet(t), t.tx_hash)}</dd>` +
    fields.map(([label, value]) => `<dt>${label}</dt><dd>${escapeHtml(String(value))}</dd>`).join('') + '</dl>' +
    (gaps.length ? `<p class="hint">Evidence gaps: ${escapeHtml(gaps.join(', '))}.</p>` : '') +
    `<button type="button" class="link" data-fcrmtx="${escapeHtml(fcKey(t))}" aria-label="Remove transfer ${index + 1} from canvas">Remove transfer</button></article>`;
}
function fcSelectEdge(key) {
  FC.selEdge = key; FC.sel = null; fcRender(); const p = $('fcPanel'); fcToggleDrawer(true);
  if (key.startsWith('link:')) {
    const l = FC.links[Number(key.slice(5))]; if (!l || !FC.nodes.has(l.from) || !FC.nodes.has(l.to)) return fcCloseEvidence();
    const fn = FC.nodes.get(l.from), tn = FC.nodes.get(l.to);
    p.innerHTML = `<div class="sectionhead"><div><h2 style="font-size:15px">${fcBridgeState(l)} bridge: ${escapeHtml(netName(l.source_network))} → ${escapeHtml(netName(l.dest_network))}</h2><small>Correlation ${escapeHtml(l.confidence || 'unavailable')} · checked ${escapeHtml(fmtTime(l.checked_at))}</small></div><button class="btn secondary" aria-label="Close evidence" data-fc="close">✕</button></div>` +
      `<p>${escapeHtml(fcTitle(fn))} → ${escapeHtml(fcTitle(tn))}</p><p>Source: ${fcEvidenceTx(l.source_network, l.source_tx)}<br>Destination: ${fcEvidenceTx(l.dest_network, l.dest_tx)}</p>` +
      (l.imported ? '<p class="hint">Imported link. Verify both transactions independently.</p>' : '') +
      (l.rationale ? `<p>${escapeHtml(l.rationale)}</p>` : '') +
      (Array.isArray(l.counter_evidence) ? l.counter_evidence : []).map(c => `<p class="hint">Counter-evidence: ${escapeHtml(c.detail || c.type)}</p>`).join('') +
      table(['Check', 'Result', 'Detail'], (l.checks || []).map(c => [escapeHtml(c.check), escapeHtml(c.result), escapeHtml(typeof c.detail === 'string' ? c.detail : JSON.stringify(c.detail || ''))])) +
      `<div class="formrow mt"><button class="btn secondary" data-fc="rmlink">Remove link</button></div><p class="hint">A bridge correlation is an analytical assessment, not proof that the same person controls both sides.</p>`;
    return;
  }
  const e = fcEdges().find(x => x.key === key); if (!e) return fcCloseEvidence();
  const fn = FC.nodes.get(e.from), tn = FC.nodes.get(e.to);
  p.innerHTML = `<div class="sectionhead"><div><h2 style="font-size:15px">${escapeHtml(fcTitle(fn))} → ${escapeHtml(fcTitle(tn))}</h2><small>${e.txs.length} transfer(s) on canvas · ${escapeHtml(netName(fn.net))}</small></div><button class="btn secondary" aria-label="Close evidence" data-fc="close">✕</button></div>` +
    table(['Asset', 'Total', 'Count'], Object.entries(e.assets).map(([s, v]) => [escapeHtml(s), escapeHtml(fcAmt(v.sum)), v.count])) +
    '<h3>Source evidence</h3>' + e.txs.map(fcEvidenceCard).join('') +
    '<p class="hint">A transfer does not establish ownership or control.</p>' +
    '<div class="formrow mt"><button class="btn secondary" data-fc="rmedge">Remove edge including filtered transfers</button></div>';
}
// Counterparties of one address from its retrieved transfers, like an explorer's "related addresses" list:
// one row per counterparty with direction, assets, number of transfers and the last activity.
function fcRelated(d, a) {
  const by = new Map();
  for (const t of d.transfers || []) {
    const inc = t.to_address === a, out = t.from_address === a;
    if (!inc && !out) continue;
    const cp = inc ? t.from_address : t.to_address;
    if (!cp || cp === a) continue;
    const r = by.get(cp) || by.set(cp, {address: cp, in: 0, out: 0, assets: new Map(), last: '', txs: []}).get(cp);
    inc ? r.in++ : r.out++;
    const asset = String(t.asset || '?'); r.assets.set(asset, (r.assets.get(asset) || 0) + (fcNum(t.amount) || 0));
    if ((t.timestamp || '') > r.last) r.last = t.timestamp || '';
    r.txs.push(t);
  }
  return [...by.values()].sort((x, y) => (y.in + y.out) - (x.in + x.out) || (y.last || '').localeCompare(x.last || ''));
}
function fcRelatedHtml(n, d, filter) {
  const rows = fcRelated(d, n.address).filter(r => !filter || r.address.includes(filter) ||
    fcTitle(FC.nodes.get(nid(n.net, r.address)) || {address: r.address, labels: fcInfo(n.net, r.address).labels || []}).toLowerCase().includes(filter));
  if (!rows.length) return '<p class="hint">No counterparties in the retrieved transfers. Use Load more history.</p>';
  return `<p class="hint">${rows.length} counterparties in the retrieved transfers. ➕ adds every transfer with that address to the canvas; click a name on the canvas to continue from it.${rows.length > 300 ? ' Only the 300 busiest are listed; use the filter box to find another.' : ''}</p>` +
    rows.slice(0, 300).map(r => {
      const info = fcInfo(n.net, r.address), cid = nid(n.net, r.address), node = FC.nodes.get(cid);
      const shown = r.txs.every(t => FC.tx.has(fcKey({...t, net: n.net})));
      const dir = r.in && r.out ? 'IN/OUT' : r.in ? 'IN' : 'OUT';
      const assets = [...r.assets.entries()].sort((x, y) => y[1] - x[1]).slice(0, 3).map(([k, v]) => `${fcAmt(v)} ${k}`).join(' · ');
      const title = fcTitle(node || {address: r.address, labels: info.labels || []});
      return `<div class="fc-item ${shown ? 'on' : ''}"><button class="btn ${shown ? 'secondary' : ''}" type="button" data-fcrel="${escapeHtml(r.address)}" title="${shown ? 'Remove from canvas' : 'Add to canvas'}" aria-label="${shown ? 'Remove' : 'Add'} ${escapeHtml(title)}">${shown ? '✓' : '+'}</button>` +
        `<span class="fc-dir ${r.in && !r.out ? 'fc-in' : 'fc-out'}">${dir}</span>` +
        `<span>${node ? `<a href="#" data-fcgo="${escapeHtml(cid)}">${escapeHtml(title)}</a>` : `<span class="mono" title="${escapeHtml(r.address)}">${escapeHtml(title)}</span>`}` +
        `${/Confirmed|Potential/.test(info.sanctions || '') ? ' <span class="badge b-bad">sanctioned</span>' : ''} ${codeBadge(info.code)}<br><span class="hint">${escapeHtml(assets)}</span></span>` +
        `<span class="hint" style="text-align:right">${r.in + r.out} transfer${r.in + r.out === 1 ? '' : 's'}<br>${escapeHtml(r.last ? new Date(r.last).toLocaleDateString() : '')}</span></div>`;
    }).join('');
}
// Number connections by their first transfer (#1 = earliest), so the order of fund movement can be read off the graph.
function fcFirstTime(e) { return e.txs.map(t => t.timestamp || '').filter(Boolean).sort()[0] || ''; }
function fcEdgeOrder(edges) {
  return new Map(edges.map(e => [e.key, fcFirstTime(e)]).sort((a, b) => (a[1] || '\uffff').localeCompare(b[1] || '\uffff') || a[0].localeCompare(b[0]))
    .map(([k], i) => [k, i + 1]));
}
// Add one transaction's transfers to the current canvas (batch add), without replacing the canvas.
async function fcAddTx(net, hash) {
  const t = await api(`/api/v1/intel/tx/${encodeURIComponent(net)}/${encodeURIComponent(hash)}`);
  const seed = FC.nodes.get(FC.seed); let added = 0;
  for (const raw of fcTwins((t.transfers || []).filter(x => x.from_address && x.to_address && x.from_address !== x.to_address))) {
    const x = {...raw, ...fcTransfer(net, raw, {...t, tx_hash: t.tx_hash || hash})};
    const k = fcKey(x); if (FC.tx.has(k)) continue;
    fcEnsureNode(net, x.from_address, seed, 'in'); fcEnsureNode(net, x.to_address, seed, 'out');
    FC.tx.set(k, x); added++;
  }
  return added;
}
// Memos: free text notes placed anywhere on the canvas (saved with the canvas, included in PNG export).
function fcWrapText(text, width) {
  const out = [];
  for (const para of String(text).split('\n')) {
    let line = '';
    for (const word of para.split(/\s+/)) {
      if ((line + ' ' + word).trim().length > width) { if (line) out.push(line); line = word; } else line = (line + ' ' + word).trim();
    }
    out.push(line);
  }
  return out.slice(0, 12);
}
function fcMemosSvg() {
  return (FC.memos || []).map(m => {
    const lines = fcWrapText(m.text, 34), h = 14 + lines.length * 16;
    return `<g class="fcmemo" data-memo="${escapeHtml(m.id)}" role="note" tabindex="0" aria-label="Memo: ${escapeHtml(m.text)}"><rect x="${m.x}" y="${m.y}" width="230" height="${h}"></rect>` +
      lines.map((l, i) => `<text x="${m.x + 10}" y="${m.y + 21 + i * 16}">${escapeHtml(l)}</text>`).join('') + '</g>';
  }).join('');
}
function fcAddMemo() {
  if (!FC.seed) return notify('Start a canvas first', 'error');
  const text = prompt('Memo text (shown on the canvas and saved with it):'); if (!text || !text.trim()) return;
  const w = $('fcWrap');
  fcPush();
  FC.memos.push({id: Math.random().toString(36).slice(2, 10), text: text.trim().slice(0, 500),
    x: Math.round((w.clientWidth / 2 - FC.view.x) / FC.view.k - 115), y: Math.round((w.clientHeight / 2 - FC.view.y) / FC.view.k - 20)});
  fcRender();
}
function fcEditMemo(id) {
  const m = FC.memos.find(x => x.id === id); if (!m) return;
  const text = prompt('Edit memo (leave empty to delete):', m.text); if (text === null) return;
  fcPush();
  if (!text.trim()) FC.memos = FC.memos.filter(x => x.id !== id); else m.text = text.trim().slice(0, 500);
  fcRender();
}
// Which counterparties an expansion adds, and why: flagged addresses first, then labelled ones, then the largest
// totals. Totals of different tokens are not comparable, so the largest of every token comes before any second largest.
// Two tokens can share a symbol, so a token is its contract and symbol together.
const FC_TIERS = ['sanctions match', 'high-risk label', 'labelled', 'ranked by amount', 'no ranked amount'];
// The letters of USDT or USDC in another order ("UDST", seen live on TRON in an exchange wallet's history).
const fcScrambled = symbol => { const x = String(symbol || '').trim().toUpperCase(), key = [...x].sort().join(''); return x !== 'USDT' && x !== 'USDC' && (key === 'DSTU' || key === 'CDSU'); };
const FC_NO_RANK_FLAGS = new Set(['unlisted_token_contract', 'dust_token', 'advert_token', 'lookalike_token', 'zero_value']);
function fcRankCounterparties(transfers, address, dir, info) {
  const rows = new Map(), tokens = new Map();
  for (const t of transfers) {
    const own = dir === 'in' ? t.to_address : t.from_address, cp = dir === 'in' ? t.from_address : t.to_address;
    if (own !== address || !cp || cp === address) continue;
    const r = rows.get(cp) || rows.set(cp, {address: cp, txs: [], sums: new Map(), lookalike: false}).get(cp), flags = t.flags || [];
    r.txs.push(t);
    if (flags.includes('lookalike_address')) r.lookalike = true;
    // The amount of a token that only borrows or imitates a known symbol says nothing, so it does not earn a place.
    // S3.19.01: the same for transfers the server marks as spam (dust and advert airdrops, look-alike symbols, zero value).
    if (flags.some(f => FC_NO_RANK_FLAGS.has(f)) || fcScrambled(t.asset) || !(fcNum(t.amount) > 0)) continue;
    const key = String(t.contract || '').toLowerCase() + '|' + t.asset;
    r.sums.set(key, (r.sums.get(key) || 0) + fcNum(t.amount));
    const token = tokens.get(key) || tokens.set(key, {asset: String(t.asset || '?'), transfers: 0, order: []}).get(key);
    token.transfers++;
  }
  tokens.forEach((token, key) => { token.order = [...rows.values()].filter(r => r.sums.has(key))
    .sort((x, y) => y.sums.get(key) - x.sums.get(key) || x.address.localeCompare(y.address));
    // Anyone can send a worthless token in. One that a single address sent waits behind the others, unless it is the native coin or a known stablecoin.
    token.once = dir === 'in' && !key.startsWith('|') && token.order.length === 1 && !/^USD[TC]$/i.test(token.asset); });
  for (const r of rows.values()) {
    const i = info(r.address) || {}, cls = fcNodeClass(i), label = (i.labels || [])[0];
    const best = [...r.sums].map(([key, sum]) => ({token: tokens.get(key), sum, place: tokens.get(key).order.indexOf(r) + 1, late: tokens.get(key).once}))
      
      .sort((x, y) => x.late - y.late || x.place - y.place || y.token.transfers - x.token.transfers)[0];
    r.tier = cls === 'bad' ? 0 : cls === 'risk' ? 1 : (i.labels || []).length ? 2 : best ? 3 : 4;
    r.place = best ? best.place : Infinity; r.late = Boolean(best?.late); r.busy = best ? best.token.transfers : 0;
    const amount = best ? `number ${best.place} of ${best.token.order.length} by ${best.token.asset} total (${fcAmt(best.sum)})${best.late ? ', a token that only this address sent' : ''}` : 'its amounts could not be ranked: missing, in a token that imitates a known one, or marked as possible spam';
    r.why = (r.tier === 0 ? 'sanctions screening: ' + i.sanctions + '; ' : r.tier === 1 ? 'high-risk label: ' + (i.labels.find(l => FC_BAD_CATEGORIES.has(String(l.category || '').toLowerCase())) || label).label + '; '
      : r.tier === 2 ? 'label: ' + label.label + '; ' : '') + amount + (r.lookalike ? '; its address looks like another one in this history, so check it carefully' : '');
  }
  return [...rows.values()].sort((x, y) => x.tier - y.tier || x.late - y.late || (x.place === y.place ? 0 : x.place - y.place) || y.busy - x.busy || y.txs.length - x.txs.length || x.address.localeCompare(y.address));
}
// The candidates of one direction that are not on the canvas yet, after the Analyze options and the Show filters.
// The filters decide who is picked; every transfer of a picked address is added, so that clearing a filter shows them all.
function fcExpansionPlan(n, d, dir) {
  const info = a => fcInfo(n.net, a), on = new Set();
  FC.tx.forEach(t => { if (tNet(t) === n.net && (dir === 'in' ? t.to_address : t.from_address) === n.address) on.add(dir === 'in' ? t.from_address : t.to_address); });
  const pass = fcShowFilter(id => FC.nodes.get(id) || info(id.slice(n.net.length + 1))), allowed = fcOptFilter(d.transfers);
  const rank = list => fcRankCounterparties(list, n.address, dir, info).filter(r => !on.has(r.address));
  const all = rank(d.transfers), pool = new Map(rank(allowed).map(r => [r.address, r])), next = rank(allowed.filter(t => pass({...t, net: n.net})));
  return {next: next.map(r => ({...r, txs: pool.get(r.address).txs})), filtered: all.length - pool.size, hidden: pool.size - next.length};
}
function fcApplyExpansion(id, d, dir, count) {
  const n = FC.nodes.get(id), picked = fcExpansionPlan(n, d, dir).next.slice(0, count);
  const added = fcAddTransfers(picked.flatMap(r => r.txs), id);
  FC.expanded.set(id + '>' + dir, {count, picked: picked.map(r => ({id: nid(n.net, r.address), why: r.why}))});
  return {picked, added};
}
function fcExpansionHtml(n, d) {
  return ['in', 'out'].map(dir => {
    const last = FC.expanded.get(n.id + '>' + dir); if (!last) return '';
    const side = dir === 'in' ? 'sources' : 'destinations', named = k => k === 1 ? side.slice(0, -1) : side, {next, filtered, hidden} = fcExpansionPlan(n, d, dir), shown = last.picked.filter(p => FC.nodes.has(p.id));
    const kinds = FC_TIERS.map((name, i) => [name, next.filter(r => r.tier === i).length]).filter(([, k]) => k).map(([name, k]) => `${k} ${name}`).join(', ');
    return `<details class="fc-expansion" open><summary>${shown.length} ${named(shown.length)} added last, ${next.length} left out</summary>` +
      (shown.length ? '<ol>' + shown.map(p => `<li><button type="button" class="link" data-fcgo="${escapeHtml(p.id)}">${escapeHtml(fcTitle(FC.nodes.get(p.id)))}</button> <span class="hint">${escapeHtml(p.why)}</span></li>`).join('') + '</ol>' : '') +
      `<p class="hint">${next.length ? `Left out: ${escapeHtml(kinds)}.` : hidden ? `No other ${side} pass the Show filters.` : `All ${side} in the transfers read are on the canvas.`}` +
      (hidden ? ` ${hidden} more do not pass the Show filters and are not counted above.` : '') +
      (filtered ? ` ${filtered} more excluded by the Analyze options.` : '') + (d.spam_hidden ? ` ${Number(d.spam_hidden)} suspected spam or fake-token transfers hidden, in both directions.` : '') +
      (d.next_cursor ? ' Older transfers are not read yet, so there can be more: use Load more history.' : '') + '</p>' +
      (next.length ? `<button type="button" class="btn secondary" data-fcnext="${dir}">Add next ${Math.min(last.count, next.length)} ${named(Math.min(last.count, next.length))}</button>` : '') + '</details>';
  }).join('');
}
async function fcExpand(id, dir, count) {
  const d = await fcLoad(id); if (!FC.nodes.has(id)) return;
  fcPush();
  const left = fcExpansionPlan(FC.nodes.get(id), d, dir).hidden, {picked, added} = fcApplyExpansion(id, d, dir, count), side = dir === 'in' ? 'source' : 'destination';
  fcRender();
  const hidden = fcFilteredOut(picked.flatMap(r => r.txs).map(t => ({...t, net: FC.nodes.get(id).net})));
  notify(added ? `Added ${picked.length} ${side} address(es), ${added} transfer(s)` + (hidden ? `; ${hidden} hidden by the Show filters` : '')
    : `No more ${dir === 'in' ? 'incoming' : 'outgoing'} counterparties in the retrieved sample${left ? ` pass the Show filters; ${left} do not` : ''}${d.next_cursor ? ' — use Load more history' : ''}`, added ? 'success' : '');
}
function fcFilteredOut(list) {
  const seen = new Set(fcVisibleTx().map(fcKey)); return list.filter(t => !seen.has(fcKey(t))).length;
}
function fcRemoveNode(id) {
  if (id === FC.seed) return notify('The root address cannot be removed. Use Clear to start again.', 'error');
  fcPush(); FC.nodes.delete(id); for (const [k, t] of FC.tx) if (tFrom(t) === id || tTo(t) === id) FC.tx.delete(k);
  FC.links = FC.links.filter(l => l.from !== id && l.to !== id);
  const used = new Set(); FC.tx.forEach(t => { used.add(tFrom(t)); used.add(tTo(t)); }); FC.links.forEach(l => { used.add(l.from); used.add(l.to); });
  FC.nodes.forEach((n, x) => { if (x !== FC.seed && !n.pinned && !used.has(x)) FC.nodes.delete(x); });
  FC.sel = null; fcToggleDrawer(false); fcRender();
}

let fcRelTimer = null;
$('fcPanel').addEventListener('input', e => {
  if (e.target.id !== 'fcRelFind') return;
  FC.relFilter = e.target.value; clearTimeout(fcRelTimer);
  fcRelTimer = setTimeout(async () => { await fcSelectNode(FC.sel); const f = $('fcRelFind'); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }, 250);
});
$('fcPanel').addEventListener('click', async e => {
  const id = FC.sel, n = FC.nodes.get(id);
  const dirb = e.target.closest('[data-fcdir]'); if (dirb) { FC.panelDir = dirb.dataset.fcdir; return fcSelectNode(id); }
  const go = e.target.closest('[data-fcgo]'); if (go) { e.preventDefault(); return fcSelectNode(go.dataset.fcgo); }
  const next = e.target.closest('[data-fcnext]');
  if (next && n) { try { await fcExpand(id, next.dataset.fcnext, FC.expanded.get(id + '>' + next.dataset.fcnext)?.count || 5); return fcSelectNode(id); } catch (err) { return notify(err.message, 'error'); } }
  const rel = e.target.closest('[data-fcrel]');
  if (rel && n) {
    const d = FC.cache.get(id); if (!d) return;
    const r = fcRelated(d, n.address).find(x => x.address === rel.dataset.fcrel); if (!r) return;
    const keys = r.txs.map(t => fcKey({...t, net: n.net}));
    if (keys.every(k => FC.tx.has(k))) {
      fcPush(); keys.forEach(k => FC.tx.delete(k));
      const cid = nid(n.net, r.address);
      const stillUsed = [...FC.tx.values()].some(t => tFrom(t) === cid || tTo(t) === cid) || FC.links.some(l => l.from === cid || l.to === cid);
      if (!stillUsed && cid !== FC.seed && !(FC.nodes.get(cid) || {}).pinned) FC.nodes.delete(cid);
    } else { fcPush(); fcAddTransfers(r.txs, id); }
    fcRender(); return fcSelectNode(id);
  }
  const sw = e.target.closest('[data-fccolor]'); if (sw && n) { fcPush(); n.color = sw.dataset.fccolor; return fcRender(); }
  const rm = e.target.closest('[data-fcrmtx]');
  if (rm) {
    fcPush();
    FC.tx.delete(rm.dataset.fcrmtx);
    // A render can reset a now-empty asset filter. Never silently substitute a hidden transfer.
    if (!fcEdges().some(edge => edge.key === FC.selEdge)) return fcCloseEvidence();
    fcSelectEdge(FC.selEdge);
    return $('fcPanel').focus();
  }
  const act = e.target.closest('[data-fc]')?.dataset.fc; if (!act) return;
  try {
    if (act === 'close') return fcCloseEvidence();
    if (act === 'in' || act === 'out') { FC.expandN = Math.max(1, Math.min(50, Math.floor(Number($('fcN').value)) || 5)); await fcExpand(id, act, FC.expandN); return fcSelectNode(id); }
    if (act === 'more') { await fcLoad(id, true); return fcSelectNode(id); }
    if (act === 'bridge') return await fcFollowBridge(n);
    if (act === 'watch') return addToWatch(n.net, n.address, 'watch');
    if (act === 'copy') { await navigator.clipboard.writeText(n.address); return notify('Address copied', 'success'); }
    if (act === 'root') { FC.seed = id; FC.net = n.net; return fcLayout(); }
    if (act === 'remove') return fcRemoveNode(id);
    if (act === 'path') return fcHighlightPath(id);
    if (act === 'paths') return fcRankPaths(id);
    if (act === 'collapse') { if (id === FC.seed) return notify('The root cannot be collapsed', 'error');
      fcPush(); FC.collapsed.has(id) ? FC.collapsed.delete(id) : FC.collapsed.add(id); fcRender(); return fcSelectNode(id); }
    if (act === 'pathsearch') { const t = prompt('PathFinder: address to search for, starting from the root (' + netName(FC.nodes.get(FC.seed).net) + ')'); if (t) await fcSearchPath(t.trim()); return; }
    if (act === 'rmlink') { fcPush(); FC.links.splice(Number(FC.selEdge.slice(5)), 1); FC.selEdge = null; fcToggleDrawer(false); return fcRender(); }
    if (act === 'rmedge') { fcPush(); const [f, t] = FC.selEdge.split('>'); for (const [k, x] of FC.tx) if (tFrom(x) === f && tTo(x) === t) FC.tx.delete(k); FC.selEdge = null; fcToggleDrawer(false); return fcRender(); }
    if (act === 'addsel') {
      const list = $('fcPanel').fcList || []; const chosen = [...$('fcPanel').querySelectorAll('[data-fci]:checked:not(:disabled)')].map(c => list[Number(c.dataset.fci)]);
      if (!chosen.length) return notify('Tick one or more transfers first', 'error');
      fcPush(); const k = fcAddTransfers(chosen, id); fcRender(); notify(`Added ${k} transfer(s) to the canvas`, 'success'); return fcSelectNode(id);
    }
  } catch (err) { setFcStatus(''); notify(err.message, 'error'); }
});
$('fcPanel').addEventListener('change', e => {
  const n = FC.nodes.get(FC.sel);
  if (e.target.id === 'fcAll') $('fcPanel').querySelectorAll('[data-fci]:not(:disabled)').forEach(c => { c.checked = e.target.checked; });
  if (n && e.target.id === 'fcNote') { fcPush(); n.note = e.target.value.slice(0, 2000); fcRender(); }
  if (n && e.target.id === 'fcAlias') { fcPush(); n.alias = e.target.value.slice(0, 60); fcRender(); }
});

// ------------------------------------------------------------------ canvas interaction
(function fcInteractions() {
  const svg = $('fcSvg'); let drag = null;
  svg.setAttribute('role', 'group');
  const panel = $('fcPanel');
  panel.tabIndex = -1;
  panel.setAttribute('aria-label', 'Fund flow evidence');
  const openEvidence = target => {
    const item = target.closest('[data-node], [data-edge]');
    if (!item) return false;
    if (item.dataset.node) fcSelectNode(item.dataset.node);
    else fcSelectEdge(item.dataset.edge);
    panel.focus();
    return true;
  };
  svg.addEventListener('keydown', e => {
    if ((e.key === 'Enter' || e.key === ' ') && openEvidence(e.target)) e.preventDefault();
  });
  svg.addEventListener('click', e => { if (e.detail === 0) openEvidence(e.target); });
  panel.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    e.stopPropagation();
    fcCloseEvidence();
  });
  const pt = e => { const r = svg.getBoundingClientRect(); return {x: (e.clientX - r.left - FC.view.x) / FC.view.k, y: (e.clientY - r.top - FC.view.y) / FC.view.k}; };
  svg.addEventListener('wheel', e => { e.preventDefault(); const f = e.deltaY < 0 ? 1.12 : 1 / 1.12; const r = svg.getBoundingClientRect(); const mx = e.clientX - r.left, my = e.clientY - r.top;
    const k = Math.max(0.15, Math.min(3, FC.view.k * f)); const g = k / FC.view.k; FC.view.x = mx - g * (mx - FC.view.x); FC.view.y = my - g * (my - FC.view.y); FC.view.k = k; fcApplyView(); }, {passive: false});
  svg.addEventListener('pointerdown', e => {
    const memo = e.target.closest('[data-memo]');
    if (memo) { const m = FC.memos.find(x => x.id === memo.dataset.memo); if (m) { const p = pt(e); drag = {memo: m, dx: p.x - m.x, dy: p.y - m.y, sx: e.clientX, sy: e.clientY, moved: false, before: fcSnapshot()}; svg.setPointerCapture(e.pointerId); } return; }
    const g = e.target.closest('[data-node]'), ed = e.target.closest('[data-edge]');
    if (g && e.shiftKey) { const id = g.dataset.node; FC.multi.has(id) ? FC.multi.delete(id) : FC.multi.add(id); fcRender(); return; }
    if (g) { const n = FC.nodes.get(g.dataset.node); const p = pt(e);
      const group = FC.multi.has(n.id) && FC.multi.size > 1 ? [...FC.multi].map(id => FC.nodes.get(id)).filter(Boolean).map(m => ({m, x: m.x, y: m.y})) : null;
      drag = {node: n, dx: p.x - n.x, dy: p.y - n.y, ox: n.x, oy: n.y, group, moved: false, sx: e.clientX, sy: e.clientY, before: fcSnapshot()}; }
    else if (ed) drag = {edge: ed.dataset.edge, sx: e.clientX, sy: e.clientY};
    else if (e.shiftKey) { const r = svg.getBoundingClientRect(); drag = {band: true, x0: e.clientX - r.left, y0: e.clientY - r.top, sx: e.clientX, sy: e.clientY}; }
    else { drag = {pan: true, ox: e.clientX - FC.view.x, oy: e.clientY - FC.view.y, sx: e.clientX, sy: e.clientY, moved: false}; svg.classList.add('panning'); }
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener('pointermove', e => {
    if (!drag) return; const far = Math.abs(e.clientX - drag.sx) + Math.abs(e.clientY - drag.sy) > 4;
    if (drag.band) { const r = svg.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, b = $('fcBand');
      Object.assign(b.style, {display: 'block', left: Math.min(x, drag.x0) + 'px', top: Math.min(y, drag.y0) + 'px', width: Math.abs(x - drag.x0) + 'px', height: Math.abs(y - drag.y0) + 'px'});
      drag.x1 = x; drag.y1 = y; return; }
    if (drag.memo && far) { const p = pt(e); drag.memo.x = Math.round(p.x - drag.dx); drag.memo.y = Math.round(p.y - drag.dy); drag.moved = true; fcRender(); return; }
    if (drag.node && far) { const p = pt(e); const nx = Math.round(p.x - drag.dx), ny = Math.round(p.y - drag.dy);
      if (drag.group) drag.group.forEach(g => { g.m.x = g.x + nx - drag.ox; g.m.y = g.y + ny - drag.oy; }); else { drag.node.x = nx; drag.node.y = ny; }
      drag.moved = true; fcRenderDrag(new Set(drag.group ? drag.group.map(g => g.m.id) : [drag.node.id])); }
    else if (drag.pan) { FC.view.x = e.clientX - drag.ox; FC.view.y = e.clientY - drag.oy; drag.moved = drag.moved || far; fcApplyView(); }
  });
  svg.addEventListener('pointerup', () => {
    if (!drag) return; const d = drag; drag = null; svg.classList.remove('panning');
    if (d.band) { $('fcBand').style.display = 'none'; if (d.x1 === undefined) return;
      const toW = (x, y) => ({x: (x - FC.view.x) / FC.view.k, y: (y - FC.view.y) / FC.view.k});
      const a = toW(Math.min(d.x0, d.x1), Math.min(d.y0, d.y1)), b = toW(Math.max(d.x0, d.x1), Math.max(d.y0, d.y1));
      $('fcNodes').querySelectorAll('[data-node]').forEach(g => { const n = FC.nodes.get(g.dataset.node); if (n && n.x >= a.x && n.x <= b.x && n.y >= a.y && n.y <= b.y) FC.multi.add(n.id); });
      return fcRender(); }
    if (d.memo) { if (d.moved) FC.undo.push(d.before); else fcEditMemo(d.memo.id); return; }
    if (d.node) { if (d.moved) { FC.undo.push(d.before); fcRender(); } else fcSelectNode(d.node.id); }
    else if (d.edge) fcSelectEdge(d.edge);
    else if (d.pan && !d.moved && (FC.sel || FC.selEdge)) { FC.sel = FC.selEdge = null; fcToggleDrawer(false); fcRender(); }
  });
  document.addEventListener('keydown', e => {
    if (!document.querySelector('.page.active[data-page="flow"]') || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '')) return;
    if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey))) { e.preventDefault(); fcRedo(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); fcUndo(); }
    if (e.key === 'Escape' && (FC.hl || FC.multi.size)) { FC.hl = null; FC.multi.clear(); fcRender(); }
    if ((e.key === 'Delete' || e.key === 'Backspace') && FC.multi.size) { e.preventDefault(); return fcRemoveSelected(); }
    if ((e.key === 'Delete' || e.key === 'Backspace') && FC.sel) { e.preventDefault(); fcRemoveNode(FC.sel); }
  });
})();
function fcRemoveSelected() {
  const ids = [...FC.multi].filter(id => id !== FC.seed); if (!ids.length) return;
  fcPush(); const undo = FC.undo.slice(); ids.forEach(id => { if (FC.nodes.has(id)) fcRemoveNode(id); }); FC.undo = undo; FC.multi.clear(); fcRender();
  notify(`Removed ${ids.length} address(es)` + (FC.multi.has(FC.seed) ? ' (the root stays)' : ''), 'success');
}
function fcUndo() { const s = FC.undo.pop(); if (!s) return notify('Nothing to undo'); (FC.redo = FC.redo || []).push(fcSnapshot()); fcRestore(s); FC.sel = FC.selEdge = null; fcToggleDrawer(false); fcRender(); }
function fcRedo() { const s = (FC.redo || []).pop(); if (!s) return notify('Nothing to redo'); FC.undo.push(fcSnapshot()); fcRestore(s); FC.sel = FC.selEdge = null; fcToggleDrawer(false); fcRender(); }

// ------------------------------------------------------------------ toolbar
function fcOptFilter(list) {
  const asset = $('fcOptAsset').value.trim().toUpperCase(), from = $('fcOptFrom').value, to = $('fcOptTo').value;
  return list.filter(t => (!asset || String(t.asset || '').toUpperCase() === asset) && (!from || (t.timestamp || '') >= from) && (!to || (t.timestamp || '').slice(0, 10) <= to));
}
async function fcDetect(address) {
  const chosen = $('fcNet').value; if (chosen) return chosen;
  const d = await api('/api/v1/chains/detect/' + encodeURIComponent(address));
  if (!d.candidates.length) throw new Error('Address format not recognised for any supported network.');
  if (d.candidates.length > 1) { $('fcNet').value = d.candidates[0].id; notify(`Several networks use this address format; using ${d.candidates[0].name || d.candidates[0].id}. Change the network list to switch.`); }
  return d.candidates[0].id;
}
async function openCanvas(network, address, opts = {}) {
  location.hash = '#flow'; if (network) $('fcNet').value = network; $('fcAddr').value = address;
  if (opts.focusIfPresent && network && FC.nodes.has(nid(network, address))) { fcSelectNode(nid(network, address)); return; }
  try { FC.net = network || await fcDetect(address); } catch (err) { return notify(err.message, 'error'); }
  $('fcNet').value = FC.net;
  FC.nodes = new Map(); FC.tx = new Map(); FC.links = []; FC.memos = []; FC.cache = new Map(); FC.expanded = new Map(); FC.undo = []; FC.sel = FC.selEdge = null; FC.invId = null; FC.multi.clear(); FC.collapsed.clear();
  let seed = fcEnsureNode(FC.net, address); FC.seed = seed.id; fcRender();
  FC.view = {k: 1, x: $('fcWrap').clientWidth / 2, y: $('fcWrap').clientHeight / 2}; fcApplyView();
  try {
    const d = await fcLoad(seed.id);
    if (d.address !== address) { FC.nodes.delete(seed.id); FC.cache.delete(seed.id); seed.address = d.address; seed.id = nid(FC.net, d.address);
      FC.nodes.set(seed.id, seed); FC.cache.set(seed.id, d); FC.seed = seed.id; }
    if (opts.empty) { fcRender(); return fcSelectNode(FC.seed); }
    const want = $('fcOptDir').value, n = Math.max(1, Math.min(50, Math.floor(Number($('fcOptN').value)) || 6));
    ['in', 'out'].filter(dir => want === 'both' || want === dir).forEach(dir => fcApplyExpansion(FC.seed, d, dir, n));
    fcLayout(); FC.undo = []; fcSelectNode(FC.seed); fcFit();
    if (!d.transfers.length) notify('No transfers retrieved for this address. ' + (d.coverage_note || ''), 'error');
    else if (!FC.tx.size) notify('Nothing to draw: no transfer passes the Analyze options and the Show filters.', 'error');
  } catch (err) { setFcStatus(''); fcRender(); notify(err.message, 'error'); }
}
const fcLooksLikeTx = v => /^(0x)?[0-9a-fA-F]{64}$/.test(v) || /^[1-9A-HJ-NP-Za-km-z]{80,90}$/.test(v);
$('fcForm').addEventListener('submit', e => { e.preventDefault(); const a = $('fcAddr').value.trim(); if (!a) return;
  if (fcLooksLikeTx(a)) { if (!$('fcNet').value) return notify('Choose the network for this transaction hash first', 'error'); return openCanvasFromTx($('fcNet').value, a); }
  openCanvas($('fcNet').value, a); });
async function openCanvasFromTx(net, hash) {
  location.hash = '#flow';
  try {
    setFcStatus('Retrieving transaction…');
    const t = await api(`/api/v1/intel/tx/${encodeURIComponent(net)}/${encodeURIComponent(hash)}`); setFcStatus('');
    const transfers = fcTwins((t.transfers || []).filter(x => x.from_address && x.to_address));
    if (!transfers.length) return notify('This transaction has no address-to-address transfers to draw.', 'error');
    FC.net = net; FC.nodes = new Map(); FC.tx = new Map(); FC.links = []; FC.memos = []; FC.cache = new Map(); FC.expanded = new Map(); FC.undo = []; FC.sel = FC.selEdge = null; FC.invId = null; FC.hl = null;
    const sender = t.from || transfers[0].from_address; const root = fcEnsureNode(net, sender); FC.seed = root.id;
    FC.cache.set('tx|' + hash, {network: net, transfers: [], counterparties: [], node_info: Object.fromEntries((t.parties || []).map(q => [q.address, {labels: q.labels, sanctions: q.sanctions, code: q.code}]))});
    transfers.forEach(x => {
      const tr = fcTransfer(net, x, {...t, tx_hash: t.tx_hash || hash});
      fcEnsureNode(net, tr.from_address, root, 'in'); fcEnsureNode(net, tr.to_address, root, 'out');
      FC.tx.set(fcKey(tr), tr);
    });
    FC.nodes.forEach(n => { const i = fcInfo(net, n.address); if (i.labels) { n.labels = i.labels; n.sanctions = i.sanctions; n.code = i.code || null; } });
    fcLayout(); FC.undo = []; notify(`Transaction ${short(hash)}: ${transfers.length} transfer(s). Click any address to keep tracing.`, 'success');
  } catch (err) { setFcStatus(''); notify(err.message, 'error'); }
}
$('fcAddBtn').addEventListener('click', async () => {
  if (!FC.seed) return notify('Start a canvas first', 'error');
  const net = $('fcNet').value || FC.net;
  const raw = prompt('Add addresses and/or transaction hashes on ' + netName(net) + ' (up to 50, separated by spaces, commas or new lines; change the network list first for another chain)'); if (!raw) return;
  const items = [...new Set(raw.split(/[\s,;]+/).map(x => x.trim()).filter(Boolean))].slice(0, 50);
  const hashes = items.filter(fcLooksLikeTx), list = items.filter(x => !fcLooksLikeTx(x)); fcPush(); let last = null;
  if (hashes.length) {
    let added = 0;
    for (const h of hashes) { try { added += await fcAddTx(net, h); } catch (err) { notify(short(h) + ': ' + err.message, 'error'); } }
    fcLayout(); fcRender(); notify(`Added ${hashes.length} transaction(s): ${added} transfer(s).`, 'success');
    if (!list.length) return;
  }
  for (const a of list) { const n = fcEnsureNode(net, a, FC.nodes.get(FC.seed), 'out'); n.pinned = true; last = n; }
  fcRender(); notify(`Added ${list.length} address(es). Click one to load its transfers.`, 'success');
  for (const a of list) { try { await fcLoad(nid(net, a)); } catch (err) { notify(short(a) + ': ' + err.message, 'error'); } }
  fcRender(); if (last) fcSelectNode(last.id);
});
['fcAsset', 'fcMin', 'fcNoZero', 'fcFrom', 'fcTo', 'fcNetFilter', 'fcRisk', 'fcHlMode'].forEach(id => $(id).addEventListener('input', () => {
  if (id === 'fcHlMode') FC.hlMode = $(id).value;
  if (!FC.seed) return;
  if (FC.selEdge && !$('fcPanel').classList.contains('hidden')) fcSelectEdge(FC.selEdge);
  else fcRender();
}));
$('fcLayoutBtn').addEventListener('click', fcLayout);
$('fcTimelineBtn').addEventListener('click', () => { FC.timeline = !FC.timeline; $('fcTimelineBtn').textContent = FC.timeline ? 'Table' : 'Timeline'; fcRenderTable(); });
$('fcFind').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return; e.preventDefault(); const q = $('fcFind').value.trim().toLowerCase(); if (!q) { FC.hl = null; return fcRender(); }
  const hits = [...FC.nodes.values()].filter(n => n.address.toLowerCase().includes(q) || fcTitle(n).toLowerCase().includes(q) || (n.labels || []).some(l => String(l.label).toLowerCase().includes(q)) || (n.note || '').toLowerCase().includes(q));
  if (!hits.length) return notify('Not on the canvas', 'error');
  FC.hl = {nodes: new Set(hits.map(n => n.id)), edges: new Set()}; fcRender();
  const n = hits[0]; FC.view.x = $('fcWrap').clientWidth / 2 - n.x * FC.view.k; FC.view.y = $('fcWrap').clientHeight / 2 - n.y * FC.view.k; fcApplyView();
  notify(`${hits.length} match(es) highlighted — press Esc to clear`, 'success');
});
$('fcFitBtn').addEventListener('click', fcFit);
['focus', 'pointerdown'].forEach(ev => $('fcJump').addEventListener(ev, fcFillJump));
// A button, not the change of the list: arrow keys change a closed list in some browsers, and the focus must not jump away while choosing.
const fcJumpGo = () => { const sel = $('fcJump'), id = sel.value; if (!id) return notify('Choose an address first', 'error'); sel.value = ''; fcGoTo(id); };
$('fcJumpGo').addEventListener('click', fcJumpGo);
$('fcJump').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); fcJumpGo(); } });
window.addEventListener('resize', () => { if (FC.drawWin) fcQueueDraw(); });
$('fcUndoBtn').addEventListener('click', fcUndo);
$('fcRedoBtn').addEventListener('click', fcRedo);
$('fcMemoBtn').addEventListener('click', fcAddMemo);
$('fcNodes').addEventListener('keydown', e => { const m = e.target.closest && e.target.closest('[data-memo]'); if (m && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); fcEditMemo(m.dataset.memo); } });
$('fcZoomIn').addEventListener('click', () => { FC.view.k = Math.min(3, FC.view.k * 1.2); fcApplyView(); });
$('fcZoomOut').addEventListener('click', () => { FC.view.k = Math.max(0.15, FC.view.k / 1.2); fcApplyView(); });
$('fcClear').addEventListener('click', () => { if (FC.nodes.size && !confirm('Clear the canvas?')) return; fcPush(); FC.nodes = new Map(); FC.tx = new Map(); FC.links = []; FC.memos = []; FC.seed = null; FC.invId = null; fcToggleDrawer(false); fcRender(); });
// The Show filters are saved with the canvas, so a reopened canvas shows what was on screen when it was saved.
const FC_FILTERS = {fcAsset: 'asset', fcMin: 'minimum amount', fcNoZero: 'hide zero-value', fcFrom: 'from date', fcTo: 'to date', fcNetFilter: 'network', fcRisk: 'risk level', fcHlMode: 'highlight'};
function fcFilterState() {
  return Object.fromEntries(Object.keys(FC_FILTERS).map(id => [id, $(id).type === 'checkbox' ? $(id).checked : $(id).value]));
}
// A canvas saved without filters, or with one this page does not know, clears them. Returns the names of those now on.
function fcApplyFilters(saved) {
  const f = saved && typeof saved === 'object' ? saved : {};
  return Object.entries(FC_FILTERS).filter(([id]) => {
    const el = $(id);
    if (el.type === 'checkbox') return (el.checked = f[id] === true);
    el.value = typeof f[id] === 'string' ? f[id].slice(0, 80) : '';
    if (el.selectedIndex === -1) el.value = '';
    if (id === 'fcHlMode') FC.hlMode = el.value;
    return Boolean(el.value);
  }).map(([, name]) => name);
}
// Same scale and same point in the middle, also when the canvas is now wider or narrower. False: nothing usable was saved.
function fcApplySavedView(v) {
  if (!v || !['k', 'x', 'y', 'w', 'h'].every(p => Number.isFinite(v[p])) || !(v.k > 0 && v.w > 0 && v.h > 0)) return false;
  const k = Math.max(0.15, Math.min(3, v.k)), w = $('fcWrap').clientWidth, h = $('fcWrap').clientHeight;
  FC.view = {k, x: w / 2 - (v.w / 2 - v.x) / v.k * k, y: h / 2 - (v.h / 2 - v.y) / v.k * k};
  fcApplyView(); return true;
}
function fcExportObject() {
  return {kind: 'canvas', version: 2, network: FC.net, seed: FC.seed, exported_at: new Date().toISOString(),
    nodes: [...FC.nodes.values()], transfers: [...FC.tx.values()], links: FC.links, memos: FC.memos, view: {...FC.view, w: $('fcWrap').clientWidth, h: $('fcWrap').clientHeight}, filters: fcFilterState(), collapsed: [...FC.collapsed],
    statement: 'Transfer source and retrieval time are recorded when available. Imported records require independent verification. Bridge links require bridge-contract evidence. Fund movement does not establish ownership or control.'};
}
$('fcJson').addEventListener('click', () => FC.seed && download(`amlpro-canvas-${FC.net}-${short(splitId(FC.seed)[1])}.json`, JSON.stringify(fcExportObject(), null, 2), 'application/json', 'fund_flow_canvas'));
$('fcImport').addEventListener('click', () => $('fcFile').click());
$('fcFile').addEventListener('change', async () => {
  const f = $('fcFile').files[0]; if (!f) return;
  try { fcLoadObject(JSON.parse(await f.text()), true); notify('Canvas imported', 'success'); } catch (e) { notify('Not a valid AMLPro canvas file: ' + e.message, 'error'); }
  $('fcFile').value = '';
});
function fcLoadObject(g, imported = false) {
  if (g.kind !== 'canvas' || !Array.isArray(g.nodes) || !Array.isArray(g.transfers)) throw new Error('missing canvas data');
  // Version 1 canvases held a single network and keyed nodes by address.
  const nodes = g.nodes.map(n => ({...n, net: n.net || g.network, id: n.id || nid(n.net || g.network, n.address), x: Number(n.x) || 0, y: Number(n.y) || 0}));
  const transfers = g.transfers.map(t => ({...t, net: t.net || g.network}));
  if (imported) {
    transfers.forEach(t => { t.imported = true; });
    (g.links || []).forEach(l => { l.imported = true; });
  }
  FC.sel = FC.selEdge = null;
  fcToggleDrawer(false);
  location.hash = '#flow'; FC.net = g.network; FC.seed = g.seed && g.seed.includes('|') ? g.seed : nid(g.network, g.seed);
  $('fcNet').value = g.network; $('fcAddr').value = splitId(FC.seed)[1] || '';
  FC.nodes = new Map(nodes.map(n => [n.id, n])); FC.tx = new Map(transfers.map(t => [fcKey(t), t])); FC.links = g.links || []; FC.memos = (Array.isArray(g.memos) ? g.memos : []).filter(m => m && typeof m.text === 'string').map(m => ({id: String(m.id || Math.random().toString(36).slice(2)), x: Number(m.x) || 0, y: Number(m.y) || 0, text: m.text.slice(0, 500)})); FC.cache = new Map(); FC.expanded = new Map(); FC.undo = []; FC.multi.clear(); FC.collapsed = new Set(g.collapsed || []);
  FC.hl = null; fcRefreshAssets(); fcAfterRender();
  const active = fcApplyFilters(g.filters);
  if (active.length && $('fcFilterRow').classList.contains('hidden')) $('fcFiltersBtn').click();
  setTimeout(() => { fcRender(); if (!fcApplySavedView(g.view)) fcFit(); if (active.length) notify('Filters saved with this canvas are on: ' + active.join(', ')); }, 30);
}
function openCanvasFromInvestigation(i) {
  fcLoadObject(i.graph); FC.invId = i.id;
  globalThis.chainCheck?.mark([...FC.tx.values()], FC.net).then(r => { if (r.changed && FC.invId === i.id) fcRender(); }).catch(() => notify('Whether the newest transfers of this canvas are still on the chain could not be checked.', 'error'));
}
function openCanvasFromTrace(network, seed, edges) {
  FC.sel = FC.selEdge = null;
  fcToggleDrawer(false);
  location.hash = '#flow'; FC.net = network; $('fcNet').value = network; $('fcAddr').value = seed;
  FC.nodes = new Map(); FC.tx = new Map(); FC.links = []; FC.memos = []; FC.cache = new Map(); FC.expanded = new Map(); FC.undo = []; FC.invId = null; FC.seed = fcEnsureNode(network, seed).id;
  fcTwins(edges).forEach(e => { const t = fcTransfer(network, e);
    fcEnsureNode(network, e.from); fcEnsureNode(network, e.to); FC.tx.set(fcKey(t), t); });
  if (typeof G !== 'undefined') G.nodes.forEach((n, a) => { const m = FC.nodes.get(nid(network, a)); if (m) { m.labels = (n.labels || []).map(l => typeof l === 'string' ? {label: l} : l); m.sanctions = n.sanctions; } });
  setTimeout(fcLayout, 30);
}
$('fcSave').addEventListener('click', async () => {
  if (!FC.seed) return; const graph = fcExportObject();
  const snapshot = {canvas_summary: {addresses: FC.nodes.size, transfers: FC.tx.size, sanctioned: [...FC.nodes.values()].filter(n => fcNodeClass(n) === 'bad').map(n => n.address)}};
  try {
    if (FC.invId) { await api('/api/v1/workspace/investigations/' + FC.invId, {method: 'PATCH', body: JSON.stringify({graph})}); return notify('Canvas saved to ' + FC.invId, 'success'); }
    const seedAddr = splitId(FC.seed)[1];
    const title = prompt('Save canvas as investigation', `Fund flow ${netName(FC.net)} ${short(seedAddr)}`); if (!title) return;
    const r = await api('/api/v1/workspace/investigations', {method: 'POST', body: JSON.stringify({title, network: FC.net, address: seedAddr, graph, snapshot})});
    FC.invId = r.id; notify('Saved as ' + r.id, 'success');
  } catch (e) { notify(e.message, 'error'); }
});
$('fcPng').addEventListener('click', () => {
  if (!FC.nodes.size) return; fcFit(); fcEnsureDrawn();   // the fitted view is drawn at once, so the picture has every address
  const svg = $('fcSvg').cloneNode(true), w = $('fcWrap').clientWidth * 2, h = $('fcWrap').clientHeight * 2;
  svg.classList.remove('fc-far');   // the picture is twice as large, so names stay in it
  svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); svg.setAttribute('width', w); svg.setAttribute('height', h); svg.setAttribute('viewBox', `0 0 ${w / 2} ${h / 2}`);
  const st = document.createElementNS('http://www.w3.org/2000/svg', 'style'); st.textContent = FC_CSS.replace(/#fcSvg\{[^}]*\}/, ''); svg.insertBefore(st, svg.firstChild);
  const img = new Image();
  img.onload = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; const ctx = c.getContext('2d'); ctx.fillStyle = '#241409'; ctx.fillRect(0, 0, w, h); ctx.drawImage(img, 0, 0);
    // Watermark and footer: who exported it, when, and which evidence it shows (digest as on the canvas).
    ctx.save(); ctx.translate(w / 2, h / 2); ctx.rotate(-Math.PI / 8); ctx.globalAlpha = 0.07; ctx.fillStyle = '#ffffff'; ctx.font = 'bold 120px sans-serif'; ctx.textAlign = 'center';
    ctx.fillText('AMLPro · CONFIDENTIAL', 0, 0); ctx.restore();
    const who = (typeof signedInUser !== 'undefined' && signedInUser && signedInUser.email) ? ` · exported by ${signedInUser.email}` : '';
    const digest = ($('fcDigest') && $('fcDigest').textContent) ? ' · ' + $('fcDigest').textContent.replace(/ \(same in.*$/, '') : '';
    ctx.fillStyle = '#8fa6c4'; ctx.font = '20px sans-serif'; ctx.fillText(`AMLPro · ${netName(FC.net)} · ${new Date().toISOString()}${who}${digest} · retrieved records only`, 20, h - 20);
    c.toBlob(b => { if (b) downloadBlob(b, `amlpro-canvas-${FC.net}.png`, 'fund_flow_canvas_image'); }); };
  img.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(new XMLSerializer().serializeToString(svg))));
});
$('fcTransfers').addEventListener('click', e => { const f = e.target.closest('[data-fcfocus]'); if (f && FC.nodes.has(f.dataset.fcfocus)) {
  fcGoTo(f.dataset.fcfocus);
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  window.scrollTo({top: 0, behavior: reduced ? 'instant' : 'smooth'}); } });
function fcInitCompare() {
  if ($('fcCompareBtn')) return;
  const toolbar = $('fcForm');
  const anchor = $('fcFiltersBtn');
  const button = document.createElement('button');
  button.id = 'fcCompareBtn'; button.type = 'button'; button.className = 'btn secondary';
  button.textContent = 'Compare wallets'; button.title = 'Compare direct transfer counterparties already loaded on this canvas';
  if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(button, anchor);
  const card = document.createElement('section');
  card.id = 'fcCompareCard'; card.className = 'card mt hidden'; card.setAttribute('aria-labelledby', 'fcCompareTitle');
  card.innerHTML = '<div class="formrow" style="justify-content:space-between"><div><h3 id="fcCompareTitle" style="margin:0">Compare wallets in this canvas</h3><p class="hint">Select 2–3 addresses. This compares direct transfer records already loaded here; it does not establish common control or causal linkage. Confidence is not assessed.</p></div><button id="fcCompareClose" type="button" class="btn secondary">Close</button></div><div id="fcCompareChoices" class="formrow mt" role="group" aria-label="Wallets to compare"></div><div class="formrow mt"><button id="fcCompareRun" type="button" class="btn" disabled>Find shared observed counterparties</button></div><div id="fcCompareResults" class="mt" aria-live="polite"></div>';
  toolbar.after(card);
  button.addEventListener('click', () => { card.classList.toggle('hidden'); fcRenderComparePicker(); });
  $('fcCompareClose').addEventListener('click', () => card.classList.add('hidden'));
  $('fcCompareChoices').addEventListener('change', e => {
    const input = e.target.closest('[data-fc-compare-wallet]');
    if (!input) return;
    const id = input.dataset.fcCompareWallet;
    if (input.checked) {
      if (FC.compareSelection.size >= 3) { input.checked = false; return notify('Compare up to three wallets at a time', 'error'); }
      FC.compareSelection.add(id);
    } else FC.compareSelection.delete(id);
    $('fcCompareResults').textContent = ''; FC.compareResultVisible = false;
    $('fcCompareRun').disabled = FC.compareSelection.size < 2;
  });
  $('fcCompareRun').addEventListener('click', () => fcShowCompareResults());
}
function fcRenderComparePicker() {
  const choices = $('fcCompareChoices');
  if (!choices || $('fcCompareCard')?.classList.contains('hidden')) return;  // drawn when it is opened
  const output = $('fcCompareResults');
  if (output && FC.compareResultVisible) {
    output.textContent = 'The canvas changed after this comparison. Run it again to refresh the evidence.';
    FC.compareResultVisible = false;
  }
  const nodes = [...FC.nodes.values()].filter(n => !FC.hidden.has(n.id) && FC.visible?.has(n.id));
  const live = new Set(nodes.map(n => n.id));
  FC.compareSelection = new Set([...FC.compareSelection].filter(id => live.has(id)));
  choices.innerHTML = nodes.length ? nodes.map(n => {
    const label = (n.alias || fcTitle(n)) + ' · ' + netName(n.net) + ' · ' + n.address;
    return '<label class="hint" style="display:inline-flex;gap:6px;align-items:center"><input type="checkbox" data-fc-compare-wallet="' + escapeHtml(n.id) + '"' +
      (FC.compareSelection.has(n.id) ? ' checked' : '') + '> ' + escapeHtml(label) + '</label>';
  }).join('') : '<p class="hint">Load transfer records onto the canvas before comparing wallets.</p>';
  const run = $('fcCompareRun');
  if (run) run.disabled = FC.compareSelection.size < 2;
}
function fcShowCompareResults() {
  const output = $('fcCompareResults');
  if (!output) return;
  const selected = [...FC.compareSelection];
  if (selected.length < 2 || selected.length > 3) { output.textContent = 'Select two or three visible wallets.'; return; }
  const results = fcCompareEvidence(selected, FC.tx.values(), nid);
  FC.compareResultVisible = true;
  if (!results.length) {
    output.innerHTML = '<p class="hint">No shared direct counterparty was observed among these wallets in the transfers currently loaded on this canvas. This does not establish that none exists outside this sample.</p>';
    return;
  }
  const blocks = results.map(group => {
    const [net, address] = splitId(group.counterparty_id);
    const evidence = group.evidence.map(item => {
      const wallet = FC.nodes.get(item.wallet_id);
      const walletName = wallet ? (wallet.alias || fcTitle(wallet)) : splitId(item.wallet_id)[1];
      const values = [item.amount == null ? null : String(item.amount), item.asset, item.timestamp ? fmtTime(item.timestamp) : 'Time unavailable',
        item.source || 'Source unavailable', item.tx_hash || 'Transaction hash unavailable'].filter(Boolean);
      return '<li><b>' + escapeHtml(walletName) + '</b> · ' + escapeHtml(item.direction === 'outgoing' ? 'sent to shared address' : 'received from shared address') + ' · ' + escapeHtml(values.join(' · ')) + '</li>';
    }).join('');
    return '<article class="card mt"><h4>' + escapeHtml(netName(net)) + ' shared observed address</h4><p><code>' + escapeHtml(address) +
      '</code> · observed beside ' + group.wallet_ids.length + ' selected wallets · confidence not assessed</p><ul>' + evidence + '</ul></article>';
  }).join('');
  output.innerHTML = '<p class="hint">Coverage is limited to transfer records loaded in this graph. Shared address overlap is not evidence of common ownership or causal connection.</p>' + blocks;
}
function initFlowCanvas() { fillNetworkSelect('fcNet', true); fcInitCompare(); }
// With a saved session the network list can arrive before this file has run; then nobody else fills the list here.
if (typeof NETS !== 'undefined' && NETS.length) initFlowCanvas();
