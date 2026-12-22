// AMLPro fund-flow canvas, advanced features (master prompt section 11):
// minimap, multi-node selection bar, network filter options, ranked path discovery with
// transaction-level evidence and relationship types, and PDF export.
'use strict';
const FCP_VERIFIED = new Set(['OFFICIALLY CONFIRMED', 'INDEPENDENTLY VERIFIED']);

// ------------------------------------------------------------------ after each render
function fcAfterRender() {
  const sel = $('fcNetFilter'), cur = sel.value, nets = [...new Set([...FC.nodes.values()].map(n => n.net))];
  const html = '<option value="">All networks</option>' + nets.map(n => `<option value="${escapeHtml(n)}" ${n === cur ? 'selected' : ''}>${escapeHtml(netName(n))}</option>`).join('');
  if (sel.innerHTML !== html) sel.innerHTML = html;
  const bar = $('fcSelBar');
  if (FC.multi.size) {
    bar.classList.remove('hidden');
    bar.innerHTML = `<b>${FC.multi.size} selected</b> ${FC_COLOURS.map(c => `<span class="fc-sw" data-fcmcolor="${c}" style="background:${c || '#2a1f10'}" title="Colour"></span>`).join('')}` +
      `<button class="btn secondary" type="button" data-fcm="remove">Remove</button><button class="btn secondary" type="button" data-fcm="clear">Clear selection</button>` +
      `<span class="hint">Drag any selected address to move them together</span>`;
  } else bar.classList.add('hidden');
}

// ------------------------------------------------------------------ minimap
function fcMinimap() {
  const box = $('fcMini'); if (!box) return;
  const ns = [...FC.nodes.values()].filter(n => !FC.hidden.has(n.id));
  if (!ns.length) { box.innerHTML = ''; box.style.display = 'none'; return; }
  box.style.display = 'block';
  const W = 180, H = 120, pad = 10;
  const minx = Math.min(...ns.map(n => n.x)) - FC_W, maxx = Math.max(...ns.map(n => n.x)) + FC_W;
  const miny = Math.min(...ns.map(n => n.y)) - FC_H, maxy = Math.max(...ns.map(n => n.y)) + FC_H;
  const k = Math.min((W - 2 * pad) / (maxx - minx), (H - 2 * pad) / (maxy - miny));
  const mx = x => pad + (x - minx) * k, my = y => pad + (y - miny) * k;
  const wrap = $('fcWrap'), vx = -FC.view.x / FC.view.k, vy = -FC.view.y / FC.view.k, vw = wrap.clientWidth / FC.view.k, vh = wrap.clientHeight / FC.view.k;
  const dot = n => { const c = fcNodeClass(n); return c === 'bad' ? '#ff6b81' : c === 'risk' ? '#f5a45d' : n.id === FC.seed ? '#4fe0b3' : c === 'entity' ? '#7aa7ff' : '#a37f5f'; };
  box.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" data-k="${k}" data-minx="${minx}" data-miny="${miny}" data-pad="${pad}">` +
    ns.map(n => `<rect x="${mx(n.x) - 3}" y="${my(n.y) - 2}" width="6" height="4" rx="1" fill="${dot(n)}"></rect>`).join('') +
    `<rect x="${mx(vx)}" y="${my(vy)}" width="${vw * k}" height="${vh * k}" fill="#ffd16612" stroke="#ffd166" stroke-width="1"></rect></svg>`;
}

// ------------------------------------------------------------------ ranked path discovery
function fcPathType(steps, target) {
  const directed = steps.every(s => s.forward);
  const tnode = FC.nodes.get(target), verified = (tnode.labels || []).filter(l => FCP_VERIFIED.has(l.classification));
  let type;
  if (directed && steps.length === 1) type = 'Direct transfer';
  else if (directed) type = 'Indirect exposure (directed flow)';
  else if (steps.length === 2 && steps[0].forward !== steps[1].forward) type = 'Shared counterparty';
  else type = 'Inferred relationship (direction changes)';
  return {type, directed, verified};
}

function fcFindPaths(fromId, toId, maxHops = 6, limit = 40) {
  const edges = fcEdges();
  const out = new Map();
  edges.forEach(e => {
    (out.get(e.from) || out.set(e.from, []).get(e.from)).push({to: e.to, edge: e, forward: true});
    (out.get(e.to) || out.set(e.to, []).get(e.to)).push({to: e.from, edge: e, forward: false});
  });
  const paths = [], stack = [[fromId, [], new Set([fromId])]];
  while (stack.length && paths.length < 2000) {
    const [at, steps, seen] = stack.pop();
    if (at === toId && steps.length) { paths.push(steps); continue; }
    if (steps.length >= maxHops) continue;
    for (const s of out.get(at) || []) if (!seen.has(s.to)) stack.push([s.to, steps.concat([{from: at, ...s}]), new Set(seen).add(s.to)]);
  }
  return paths.map(steps => {
    const info = fcPathType(steps, toId), minTx = Math.min(...steps.map(s => s.edge.txs.length));
    return {steps, ...info, hops: steps.length, minTx, score: [info.directed ? 0 : 1, steps.length, -minTx]};
  }).sort((a, b) => a.score[0] - b.score[0] || a.score[1] - b.score[1] || a.score[2] - b.score[2]).slice(0, limit);
}

function fcRankPaths(targetId) {
  if (!FC.seed || targetId === FC.seed) return notify('Choose an address other than the root', 'error');
  const maxHops = Math.max(1, Math.min(8, Number(prompt('Maximum hops (1–8)', '6')) || 6));
  const paths = fcFindPaths(FC.seed, targetId, maxHops);
  const p = $('fcPanel'); p.classList.remove('hidden');
  FC.rankedPaths = paths;
  const t = FC.nodes.get(targetId);
  p.innerHTML = `<div class="sectionhead"><div><h2 style="font-size:15px">Paths: root → ${escapeHtml(fcTitle(t))}</h2><small>${paths.length} path(s) on the canvas within ${maxHops} hops, using the current filters</small></div><button class="btn secondary" data-fc="close">✕</button></div>` +
    (paths.length ? paths.map((r, i) => `<div class="card" style="padding:10px;margin-bottom:8px"><div class="sectionhead"><b>#${i + 1} · ${escapeHtml(r.type)}</b><button class="btn secondary" type="button" data-fcpath="${i}">Highlight</button></div>` +
      `<p class="hint">${r.hops} hop(s) · weakest step has ${r.minTx} transfer(s)${r.verified.length ? ' · target has verified attribution: ' + escapeHtml(r.verified.map(l => l.label + ' (' + l.classification + ')').join(', ')) : ''}</p>` +
      r.steps.map(s => { const a = FC.nodes.get(s.from), b = FC.nodes.get(s.to), txs = s.edge.txs.slice(0, 3);
        return `<div class="fc-step"><span class="hint">${s.forward ? 'sends →' : '← receives'}</span><span>${escapeHtml(fcTitle(a))} ${s.forward ? '→' : '←'} ${escapeHtml(fcTitle(b))}<br>` +
          txs.map(x => `${txLink(tNet(x), x.tx_hash)} ${escapeHtml(fcAmt(fcNum(x.amount)) + ' ' + x.asset)} <small class="hint">${escapeHtml(fmtTime(x.timestamp))}</small>`).join('<br>') +
          (s.edge.txs.length > 3 ? `<br><small class="hint">+${s.edge.txs.length - 3} more</small>` : '') + '</span><span></span></div>'; }).join('') +
      (r.steps.length > 1 ? `<p class="hint">Intermediate wallets: ${r.steps.slice(0, -1).map(s => escapeHtml(fcTitle(FC.nodes.get(s.to)))).join(', ')}</p>` : '') + '</div>').join('')
      : '<p class="hint">No path between the root and this address on the canvas. Expand more addresses or use "Search path (auto)". A missing path is not proof that none exists.</p>') +
    '<p class="hint">Ranking: directed flows first, then fewer hops, then paths whose weakest step has more transfers. Paths describe fund movement only; they never prove common ownership. "Shared counterparty" means both addresses sent to, or both received from, the same address.</p>';
}

// ------------------------------------------------------------------ wiring
document.addEventListener('DOMContentLoaded', () => {
  $('fcMini').addEventListener('click', e => {
    const svg = $('fcMini').querySelector('svg'); if (!svg) return;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
    const k = Number(svg.dataset.k), pad = Number(svg.dataset.pad);
    const wx = (pt.x - pad) / k + Number(svg.dataset.minx), wy = (pt.y - pad) / k + Number(svg.dataset.miny);
    FC.view.x = $('fcWrap').clientWidth / 2 - wx * FC.view.k; FC.view.y = $('fcWrap').clientHeight / 2 - wy * FC.view.k; fcApplyView();
  });
  $('fcSelBar').addEventListener('click', e => {
    const c = e.target.closest('[data-fcmcolor]');
    if (c) { fcPush(); FC.multi.forEach(id => { const n = FC.nodes.get(id); if (n) n.color = c.dataset.fcmcolor; }); return fcRender(); }
    const a = e.target.closest('[data-fcm]')?.dataset.fcm;
    if (a === 'remove') fcRemoveSelected();
    if (a === 'clear') { FC.multi.clear(); fcRender(); }
  });
  $('fcPanel').addEventListener('click', e => {
    const b = e.target.closest('[data-fcpath]'); if (!b) return;
    const r = (FC.rankedPaths || [])[Number(b.dataset.fcpath)]; if (!r) return;
    FC.hl = {nodes: new Set([FC.seed, ...r.steps.map(s => s.to)]), edges: new Set(r.steps.map(s => s.edge.key))}; fcRender();
    notify('Path highlighted — press Esc to clear', 'success');
  });
  $('fcPdf').addEventListener('click', async () => {
    if (!FC.nodes.size) return notify('Start a canvas first', 'error');
    const g = fcExportObject();
    try {
      await downloadPost('/api/v1/intel/canvas/pdf', {title: `Fund flow ${netName(FC.net)} ${short(splitId(FC.seed)[1])}`, network: FC.net, seed: FC.seed,
        nodes: g.nodes.filter(n => !FC.hidden.has(n.id)).slice(0, 400), transfers: fcVisibleTx().slice(0, 3000), links: g.links}, 'amlpro-canvas.pdf');
      notify('PDF downloaded (visible addresses and transfers, with transaction hashes)', 'success');
    } catch (err) { notify(err.message, 'error'); }
  });
  const css = document.createElement('style');
  css.textContent = `#fcMini{position:absolute;left:12px;top:10px;background:#0d0b07e6;border:1px solid var(--line);border-radius:8px;cursor:pointer;display:none}
#fcSelBar{position:absolute;left:204px;top:10px;max-width:calc(100% - 420px);flex-wrap:wrap;display:flex;gap:6px;align-items:center;background:#0d0b07f0;border:1px solid #ffd16655;border-radius:10px;padding:6px 10px;font-size:12px}
#fcSelBar .btn{padding:5px 9px}
.fc-toolbar{gap:6px}.fc-toolbar .btn{padding:6px 10px;font-size:12.5px}.fc-toolbar .field{padding:6px 8px;font-size:12.5px}.fc-toolbar input[type=date]{width:128px}`;
  document.head.appendChild(css);
});
