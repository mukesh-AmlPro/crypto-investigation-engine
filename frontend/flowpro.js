// AMLPro fund-flow canvas, advanced features (master prompt section 11):
// minimap, multi-node selection bar, network filter options, ranked path discovery with
// transaction-level evidence and relationship types, replay in time order, and PDF and GraphML export.
'use strict';
const FCP_VERIFIED = new Set(['OFFICIALLY CONFIRMED', 'INDEPENDENTLY VERIFIED']);

// ------------------------------------------------------------------ after each render
function fcAfterRender() {
  fcReplaySync();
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
// The dots are drawn again only after the canvas was drawn again (FC.miniStale); panning and zooming move only the view frame,
// so a step of the view costs the same with 20 or 2,000 addresses (S12.20.04).
function fcMiniFrame(svg) {
  const k = Number(svg.dataset.k), pad = Number(svg.dataset.pad), minx = Number(svg.dataset.minx), miny = Number(svg.dataset.miny), wrap = $('fcWrap');
  const vx = -FC.view.x / FC.view.k, vy = -FC.view.y / FC.view.k, vw = wrap.clientWidth / FC.view.k, vh = wrap.clientHeight / FC.view.k;
  return {x: pad + (vx - minx) * k, y: pad + (vy - miny) * k, width: vw * k, height: vh * k};
}
function fcMinimap() {
  const box = $('fcMini'); if (!box) return;
  const old = box.querySelector('svg'), frame = old && old.querySelector('rect.fc-mini-view');
  if (!FC.miniStale && frame) { for (const [a, v] of Object.entries(fcMiniFrame(old))) frame.setAttribute(a, v); return; }
  FC.miniStale = false;
  const ns = [...FC.nodes.values()].filter(n => !FC.hidden.has(n.id));
  if (!ns.length) { box.innerHTML = ''; box.style.display = 'none'; return; }
  box.style.display = 'block';
  const W = 180, H = 120, pad = 10;
  let minx = Infinity, maxx = -Infinity, miny = Infinity, maxy = -Infinity;
  for (const n of ns) { minx = Math.min(minx, n.x); maxx = Math.max(maxx, n.x); miny = Math.min(miny, n.y); maxy = Math.max(maxy, n.y); }
  minx -= FC_W; maxx += FC_W; miny -= FC_H; maxy += FC_H;
  const k = Math.min((W - 2 * pad) / (maxx - minx), (H - 2 * pad) / (maxy - miny));
  const mx = x => pad + (x - minx) * k, my = y => pad + (y - miny) * k;
  const dot = n => { const c = fcNodeClass(n); return c === 'bad' ? '#ff6b81' : c === 'risk' ? '#f5a45d' : n.id === FC.seed ? '#4fe0b3' : c === 'entity' ? '#7aa7ff' : '#a37f5f'; };
  box.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" data-k="${k}" data-minx="${minx}" data-miny="${miny}" data-pad="${pad}">` +
    ns.map(n => `<rect x="${mx(n.x) - 3}" y="${my(n.y) - 2}" width="6" height="4" rx="1" fill="${dot(n)}"></rect>`).join('') +
    `<rect class="fc-mini-view" fill="#ffd16612" stroke="#ffd166" stroke-width="1"></rect></svg>`;
  const svg = box.querySelector('svg'), view = svg.querySelector('rect.fc-mini-view');
  for (const [a, v] of Object.entries(fcMiniFrame(svg))) view.setAttribute(a, v);
}

// ------------------------------------------------------------------ ranked path discovery
function fcPathType(steps, target) {
  const directed = steps.every(s => s.forward);
  const tnode = FC.nodes.get(target), verified = (tnode.labels || []).filter(l => FCP_VERIFIED.has(l.classification));
  let type;
  if (directed && steps.length === 1) type = 'Direct transfer';
  else if (directed && !fcOrderPossible(steps)) return {type: 'Impossible order: a later step happened before the money arrived', directed: false, verified};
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
  const more = stack.length > 0 || paths.length > limit;  // a limit ended the search, so there can be routes that are not listed
  const ranked = paths.map(steps => {
    const info = fcPathType(steps, toId), minTx = Math.min(...steps.map(s => s.edge.txs.length));
    return {steps, ...info, hops: steps.length, minTx, score: [info.directed ? 0 : 1, steps.length, -minTx]};
  }).sort((a, b) => a.score[0] - b.score[0] || a.score[1] - b.score[1] || a.score[2] - b.score[2]).slice(0, limit);
  ranked.more = more;
  return ranked;
}
// Can the transfers of these steps follow one another in time? The earliest fitting transfer of each step is taken. A step with an undated transfer stays possible.
function fcOrderPossible(steps) {
  let at = -Infinity;
  for (const s of steps) {
    const times = s.edge.txs.map(t => Date.parse(t.timestamp || ''));
    if (times.some(x => !Number.isFinite(x))) continue;
    const next = Math.min(...times.filter(x => x >= at));
    if (!Number.isFinite(next)) return false;
    at = next;
  }
  return true;
}

function fcRankPaths(targetId) {
  if (!FC.seed || targetId === FC.seed) return notify('Choose an address other than the root', 'error');
  const maxHops = Math.max(1, Math.min(8, Number(prompt('Maximum hops (1–8)', '6')) || 6));
  const paths = fcFindPaths(FC.seed, targetId, maxHops);
  const p = $('fcPanel'); p.classList.remove('hidden');
  FC.rankedPaths = paths;
  const t = FC.nodes.get(targetId);
  p.innerHTML = `<div class="sectionhead"><div><h2 style="font-size:15px">Paths: root → ${escapeHtml(fcTitle(t))}</h2><small>${paths.length} path(s) on the canvas within ${maxHops} hops, using the current filters${paths.more ? '. More routes exist than are listed: the search stopped at its limit, so use filters or fewer hops' : ''}</small></div><button class="btn secondary" data-fc="close">✕</button></div>` +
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

// ------------------------------------------------------------------ replay in time order
// The transfers now shown, oldest first. Two transfers in the same second are ordered by block and hash only, so
// their real order is not known. A transfer without a usable time cannot be placed: it is counted, never guessed.
function fcReplayList(transfers) {
  const timed = transfers.map(t => ({t, at: Date.parse(t.timestamp || '')})).filter(r => Number.isFinite(r.at));
  timed.sort((a, b) => a.at - b.at || (Number(a.t.block) || 0) - (Number(b.t.block) || 0) || String(a.t.tx_hash).localeCompare(String(b.t.tx_hash)) || fcKey(a.t).localeCompare(fcKey(b.t)));
  return {list: timed.map(r => r.t), untimed: transfers.length - timed.length};
}
const fcReducedMotion = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
function fcReplayPause() { if (FC.replay) { clearInterval(FC.replay.timer); FC.replay.timer = null; } }
// Emphasise the transfer at this step, keep the earlier ones as they are, and dim the later ones.
function fcReplayHighlight(list, i) {
  const seen = new Set();
  list.slice(0, i).forEach(t => { const f = tFrom(t), to = tTo(t); seen.add(f).add(to).add(f + '>' + to); });
  const f = tFrom(list[i]), to = tTo(list[i]);
  return {nodes: new Set([f, to]), edges: new Set([f + '>' + to]), seen, replay: true};
}
function fcReplayShow(i) {
  const r = FC.replay; if (!r) return;
  r.i = Math.max(0, Math.min(r.list.length - 1, i));
  FC.hl = fcReplayHighlight(r.list, r.i);
  // Only classes change between steps: drawing everything again would lose the keyboard focus and the table position.
  $('fcSvg').querySelectorAll('[data-edge], [data-node]').forEach(el => {
    const key = el.dataset.edge || el.dataset.node, on = (el.dataset.edge ? FC.hl.edges : FC.hl.nodes).has(key);
    el.classList.toggle('hl', on); el.classList.toggle('fc-dim', !on && !FC.hl.seen.has(key)); el.classList.remove('hot');
  });
  const t = r.list[r.i], a = FC.nodes.get(tFrom(t)), b = FC.nodes.get(tTo(t)), wrap = $('fcWrap'), v = FC.view;
  const inside = n => { const x = n.x * v.k + v.x, y = n.y * v.k + v.y; return x > 40 && x < wrap.clientWidth - 40 && y > 20 && y < wrap.clientHeight - 20; };
  if (![a, b].every(inside)) { v.x = wrap.clientWidth / 2 - (a.x + b.x) / 2 * v.k; v.y = wrap.clientHeight / 2 - (a.y + b.y) / 2 * v.k; fcApplyView(); }
  if (r.i === r.list.length - 1) fcReplayPause();
  fcReplayBar();
}
function fcReplayBar() {
  const r = FC.replay, box = $('fcReplay');
  box.classList.toggle('hidden', !r); $('fcReplayBtn').setAttribute('aria-pressed', String(Boolean(r)));
  if (!r) return;
  const t = r.list[r.i], still = fcReducedMotion();
  $('fcReplayPrev').disabled = r.i === 0; $('fcReplayNext').disabled = r.i === r.list.length - 1;
  $('fcReplayPlay').classList.toggle('hidden', still); $('fcReplayPlay').textContent = r.timer ? 'Pause' : 'Play';
  $('fcReplaySpeed').classList.toggle('hidden', still);
  const range = $('fcReplayRange'); range.max = r.list.length; range.value = r.i + 1;
  $('fcReplayText').textContent = `Transfer ${r.i + 1} of ${r.list.length} · ${fmtTime(t.timestamp)} · ${fcTitle(FC.nodes.get(tFrom(t)))} → ${fcTitle(FC.nodes.get(tTo(t)))} · ${fcAmt(fcNum(t.amount))} ${t.asset || 'unknown asset'}`;
  // Every step is read out when the reader moves; while it plays that would never stop.
  $('fcReplayText').setAttribute('aria-live', r.timer ? 'off' : 'polite');
  $('fcReplayNote').textContent = 'Plays the transfers shown on the canvas, oldest first. Order in time does not prove that the same money moved on.' +
    (r.untimed ? ` ${r.untimed} transfer(s) have no usable time and are not played.` : '') + (still ? ' Your device asks for less motion, so use the step buttons.' : '');
}
function fcReplayStop(render = true) { fcReplayPause(); FC.replay = null; if (FC.hl?.replay) FC.hl = null; fcReplayBar(); if (render) fcRender(); }
function fcReplayStart() {
  if (FC.replay) return fcReplayStop();
  const {list, untimed} = fcReplayList(fcVisibleTx());
  if (!list.length) return notify(untimed ? 'None of the transfers shown has a usable time, so they cannot be played in order.' : 'There are no transfers on the canvas to play', 'error');
  if (typeof FC3D !== 'undefined' && FC3D.on) fc3dToggle(false);
  FC.replay = {list, untimed, i: 0, timer: null, keys: list.map(fcKey).join()};
  fcReplayShow(0);
}
function fcReplayToggle() {
  const r = FC.replay; if (!r || fcReducedMotion()) return;
  if (r.timer) { fcReplayPause(); return fcReplayBar(); }
  if (r.i === r.list.length - 1) fcReplayShow(0);
  r.timer = setInterval(() => fcReplayShow(r.i + 1), Number($('fcReplaySpeed').value) || 1000);
  fcReplayBar();
}
// The canvas was drawn again. End the replay when another highlight took over; start its list again when the transfers changed.
function fcReplaySync() {
  const r = FC.replay; if (!r) return;
  if (!FC.hl?.replay) return fcReplayStop(false);
  const {list, untimed} = fcReplayList(fcVisibleTx()), keys = list.map(fcKey).join();
  if (keys === r.keys) return;
  fcReplayPause();
  if (!list.length) { FC.hl = null; fcReplayStop(false); return void setTimeout(fcRender); }
  const at = list.findIndex(t => fcKey(t) === fcKey(r.list[r.i]));
  Object.assign(r, {list, untimed, keys}); fcReplayShow(Math.max(0, at));
}

// ------------------------------------------------------------------ PDF and GraphML of what is shown
const FC_EXPORT_NODES = 400, FC_EXPORT_TRANSFERS = 3000;
async function fcExportShown(kind) {
  if (!FC.nodes.size) return notify('Start a canvas first', 'error');
  const g = fcExportObject(), nodes = g.nodes.filter(n => kind === 'graphml' ? FC.visible.has(n.id) : !FC.hidden.has(n.id)), transfers = fcVisibleTx();
  const over = nodes.length > FC_EXPORT_NODES || transfers.length > FC_EXPORT_TRANSFERS;
  if (over && kind === 'graphml') return notify(`Too large for one file: ${nodes.length} addresses and ${transfers.length} transfers are shown, and the limit is ${FC_EXPORT_NODES} and ${FC_EXPORT_TRANSFERS}. Use the filters first.`, 'error');
  try {
    await downloadPost('/api/v1/intel/canvas/' + kind, {title: `Fund flow ${netName(FC.net)} ${short(splitId(FC.seed)[1])}`, network: FC.net, seed: FC.seed,
      nodes: nodes.slice(0, FC_EXPORT_NODES), transfers: transfers.slice(0, FC_EXPORT_TRANSFERS), links: g.links}, 'amlpro-canvas.' + kind);
    notify(over ? `PDF downloaded, but it is not complete: it holds the first ${Math.min(nodes.length, FC_EXPORT_NODES)} of ${nodes.length} addresses and ${Math.min(transfers.length, FC_EXPORT_TRANSFERS)} of ${transfers.length} transfers`
      : `${kind === 'pdf' ? 'PDF' : 'GraphML'} downloaded (visible addresses and transfers, with transaction hashes)`, over ? 'error' : 'success');
  } catch (err) { notify(err.message, 'error'); }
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
  $('fcPdf').addEventListener('click', () => fcExportShown('pdf'));
  $('fcGraphml').addEventListener('click', () => fcExportShown('graphml'));
  $('fcReplayBtn').addEventListener('click', fcReplayStart);
  $('fcReplayClose').addEventListener('click', () => { fcReplayStop(); $('fcReplayBtn').focus(); });
  $('fcReplayPlay').addEventListener('click', fcReplayToggle);
  const step = to => { fcReplayPause(); fcReplayShow(to); };
  $('fcReplayPrev').addEventListener('click', () => step(FC.replay.i - 1));
  $('fcReplayNext').addEventListener('click', () => step(FC.replay.i + 1));
  $('fcReplayRange').addEventListener('input', () => step(Number($('fcReplayRange').value) - 1));
  $('fcReplaySpeed').addEventListener('change', () => { if (FC.replay?.timer) { fcReplayPause(); fcReplayToggle(); } });
  window.addEventListener('hashchange', () => { if (FC.replay?.timer && !location.hash.startsWith('#flow')) { fcReplayPause(); fcReplayBar(); } });
  const css = document.createElement('style');
  css.textContent = `#fcMini{position:absolute;left:12px;top:10px;background:#0d0b07e6;border:1px solid var(--line);border-radius:8px;cursor:pointer;display:none}
#fcSelBar{position:absolute;left:204px;top:10px;max-width:calc(100% - 420px);flex-wrap:wrap;display:flex;gap:6px;align-items:center;background:#0d0b07f0;border:1px solid #ffd16655;border-radius:10px;padding:6px 10px;font-size:12px}
#fcSelBar .btn{padding:5px 9px}
.fc-toolbar{gap:6px}.fc-toolbar .btn{padding:6px 10px;font-size:12.5px}.fc-toolbar .field{padding:6px 8px;font-size:12.5px}.fc-toolbar input[type=date]{width:128px}`;
  document.head.appendChild(css);
});
