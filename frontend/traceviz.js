// AMLPro Trace workspace views (S12.21.01, design reference docs/design/references/03-trace.jpg).
// Adds a summary strip and Graph / Sankey / Timeline / Counterparties / Evidence tabs to the fund flow canvas.
// Every figure is computed from the transfers already on the canvas (FC.tx, retrieved by flow.js from
// GET /api/v1/intel/flow). Nothing is estimated, and amounts in different assets are never added together.
'use strict';
(function () {
  const TABS = [['graph', 'Graph'], ['sankey', 'Sankey'], ['timeline', 'Timeline'], ['counterparties', 'Counterparties'], ['evidence', 'Evidence']];
  const TV = {tab: 'graph', asset: ''};
  const e = s => escapeHtml(s);
  const card = () => document.querySelector('section[data-page="flow"] > .card');
  const ready = () => typeof FC !== 'undefined' && typeof fcVisibleTx === 'function' && $('fcForm') && card();

  function txs() { try { return fcVisibleTx(); } catch { return []; } }
  // Two tokens can use one symbol. Then each name carries its contract, so their amounts are never added together (S3.2).
  const contractOf = t => { const c = String(t.contract || '').trim(); return /^0x/i.test(c) ? c.toLowerCase() : c; };
  function namer(list) {
    const seen = new Map();
    for (const t of list) if (t.asset) (seen.get(t.asset) || seen.set(t.asset, new Set()).get(t.asset)).add(contractOf(t));
    return t => { const c = contractOf(t); return t.asset && seen.get(t.asset)?.size > 1 && c ? `${t.asset} (${c.slice(0, 8)}…${c.slice(-4)})` : t.asset; };
  }
  function assetsOf(list) {
    const name = namer(list), m = new Map(); for (const t of list) if (t.asset) m.set(name(t), (m.get(name(t)) || 0) + 1);
    return [...m.entries()].sort((a, b) => b[1] - a[1]).map(x => x[0]);
  }
  function pickAsset(list) { const a = assetsOf(list); if (!a.includes(TV.asset)) TV.asset = a[0] || ''; return a; }
  const amt = t => fcNum(t.amount);
  const fmt = n => fcAmt(n);
  const nodeOf = (net, a) => FC.nodes.get(nid(net, a));
  const titleOf = id => { const n = FC.nodes.get(id); return n ? fcTitle(n) : short(splitId(id)[1]); };
  const riskOf = id => { const n = FC.nodes.get(id); if (!n) return ''; const c = fcNodeClass(n);
    return c === 'bad' ? '<span class="badge b-Critical">Sanctioned</span>' : c === 'risk' ? '<span class="badge b-High">High-risk label</span>'
      : c === 'entity' ? '<span class="badge">Labelled</span>' : c === 'bridge' ? '<span class="badge">Bridge</span>' : ''; };
  const day = ts => (ts || '').slice(0, 10);
  const when = ts => ts ? ts.replace('T', ' ').slice(0, 16) + ' UTC' : 'time not reported';

  function focusNode(id) {
    if (!FC.nodes.has(id)) return;
    setTab('graph');
    const n = FC.nodes.get(id);
    FC.view.x = $('fcWrap').clientWidth / 2 - n.x * FC.view.k; FC.view.y = $('fcWrap').clientHeight / 2 - n.y * FC.view.k;
    fcApplyView(); fcSelectNode(n.id);
  }

  function mount() {
    if ($('tvHead')) return;
    const form = $('fcForm');
    form.setAttribute('aria-label', 'Trace parameters');
    form.insertAdjacentHTML('afterbegin', '<h3 class="tv-parameters">Trace parameters</h3>');
    for (const [id, title] of [['fcNet', 'Network'], ['fcAddr', 'Wallet address or transaction hash'], ['fcFind', 'Find on canvas']]) {
      const field = $(id);
      if (!field || field.labels?.length) continue;
      const label = document.createElement('label');
      label.htmlFor = id;
      label.className = 'tv-field-label';
      label.textContent = title;
      field.before(label);
    }
    $('fcForm').insertAdjacentHTML('afterend', `<div class="tv-head" id="tvHead"><div class="ds-strip" id="tvStrip"></div>
      <div class="ds-tabs" role="tablist" aria-label="Trace views">${TABS.map(([k, l]) =>
        `<button type="button" role="tab" id="tvTab-${k}" data-tv="${k}" aria-selected="${k === TV.tab}" aria-controls="tvPanel">${l}</button>`).join('')}</div></div>
      <div class="tv-panel hidden" id="tvPanel" role="tabpanel" tabindex="0"></div>`);
    $('tvHead').addEventListener('click', ev => { const b = ev.target.closest('[data-tv]'); if (b) setTab(b.dataset.tv); });
    $('tvHead').addEventListener('keydown', ev => {
      if (!['ArrowLeft', 'ArrowRight'].includes(ev.key) || !ev.target.closest('[role="tab"]')) return;
      const i = TABS.findIndex(([k]) => k === TV.tab), n = (i + (ev.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length;
      setTab(TABS[n][0]); $('tvTab-' + TABS[n][0]).focus();
    });
    $('tvPanel').addEventListener('click', ev => {
      const f = ev.target.closest('[data-tvfocus]'); if (f) return focusNode(f.dataset.tvfocus);
    });
    $('tvPanel').addEventListener('change', ev => { if (ev.target.id === 'tvAsset') { TV.asset = ev.target.value; render(); } });
    if ($('fcZoom') && !$('fcZoomPct')) {
      $('fcZoomIn').setAttribute('aria-label', 'Zoom in'); $('fcZoomOut').setAttribute('aria-label', 'Zoom out');
      $('fcZoom').insertAdjacentHTML('beforeend', '<button class="btn secondary" type="button" id="fcZoomFit" title="Show the whole graph">Fit</button><span id="fcZoomPct" class="hint" title="Zoom"></span>');
      $('fcZoomFit').addEventListener('click', () => fcFit());
      // Opening the evidence panel makes the graph narrower: fit it again, unless the person has moved or zoomed it.
      let width = $('fcWrap').clientWidth;
      if (typeof ResizeObserver !== 'undefined') new ResizeObserver(() => { const now = $('fcWrap').clientWidth; if (now > 0 && Math.abs(now - width) > 40 && FC.fitted && ['k', 'x', 'y'].every(p => FC.view[p] === FC.fitted[p])) fcFit(); if (now > 0) width = now; }).observe($('fcWrap'));
    }
    new MutationObserver(() => render()).observe($('fcStats'), {childList: true, characterData: true, subtree: true});
    render();
  }

  document.addEventListener('amlpro:case-open', () => { if ($('tvStrip') && ready()) render(); });

  function setTab(k) {
    TV.tab = k;
    for (const [t] of TABS) $('tvTab-' + t).setAttribute('aria-selected', String(t === k));
    card().classList.toggle('tv-alt', k !== 'graph');
    $('tvPanel').classList.toggle('hidden', k === 'graph');
    render();
  }

  function strip(list) {
    const nets = new Set([...FC.nodes.values()].map(n => n.net));
    const times = list.map(t => t.timestamp).filter(Boolean).sort();
    const flagged = [...FC.nodes.values()].filter(n => ['bad', 'risk'].includes(fcNodeClass(n))).length;
    const assets = assetsOf(list);
    const name = namer(list), totals = assets.slice(0, 2).map(a => fmt(list.filter(t => name(t) === a).reduce((s, t) => s + amt(t), 0)) + ' ' + a).join(' · ');
    const open = typeof selectedCaseId !== 'undefined' && selectedCaseId && globalThis.openCaseRecord;
    const cells = [['Case', {html: open ? `<button class="link" type="button" data-dash-case="${e(open.id)}">${e(open.title.length > 34 ? open.title.slice(0, 32) + '…' : open.title)}</button>` : '<a class="link" href="#cases">none open</a>'}], ['Network', nets.size ? [...nets].map(netName).join(' + ') : '—'],
      ['Root address', FC.seed ? {html: `<span class="mono">${e(short(splitId(FC.seed)[1]))}</span>`} : '—'],
      ['Addresses', (FC.visible ? FC.visible.size : FC.nodes.size).toLocaleString()], ['Transfers', list.length.toLocaleString()],
      ['Value moved', totals || '—'], ['Period', times.length ? `${day(times[0])} – ${day(times.at(-1))}` : '—'],
      ['Flagged addresses', flagged.toLocaleString()]];
    return cells.map(([k, v]) => `<div><small>${k}</small><b>${v && v.html ? v.html : e(v)}</b></div>`).join('');
  }

  function assetPicker(assets) {
    if (assets.length < 2) return assets.length ? `<span class="hint">Asset: ${e(assets[0])}</span>` : '';
    return `<label class="hint">Asset <select class="field" id="tvAsset">${assets.map(a => `<option ${a === TV.asset ? 'selected' : ''}>${e(a)}</option>`).join('')}</select></label>`;
  }

  function sankey(list) {
    const assets = pickAsset(list);
    const focus = FC.sel && FC.nodes.has(FC.sel) ? FC.sel : FC.seed;
    const head = `<div class="ds-panel-head"><div><h3>Value flow through ${e(focus ? titleOf(focus) : 'the root')}</h3>
      <small class="hint">Senders on the left, receivers on the right, band width = ${e(TV.asset || 'amount')} moved. Select an address on the graph to centre the flow on it.</small></div>${assetPicker(assets)}</div>`;
    if (!focus) return head + '<div class="ds-empty">Start a canvas to see where value comes from and where it goes.</div>';
    const name = namer(list), rel = list.filter(t => name(t) === TV.asset);
    const group = (pick, key) => {
      const m = new Map(); for (const t of rel.filter(pick)) { const k = key(t); m.set(k, (m.get(k) || 0) + amt(t)); }
      const arr = [...m.entries()].sort((a, b) => b[1] - a[1]); const top = arr.slice(0, 7), rest = arr.slice(7);
      if (rest.length) top.push([`__other${rest.length}`, rest.reduce((s, x) => s + x[1], 0)]);
      return top.filter(x => x[1] > 0);
    };
    const ins = group(t => tTo(t) === focus, tFrom), outs = group(t => tFrom(t) === focus, tTo);
    if (!ins.length && !outs.length) return head + `<div class="ds-empty">No ${TV.asset ? e(TV.asset) + ' ' : ''}transfers into or out of this address on the canvas yet.</div>`;
    const W = 980, SLOT = 38, TOP = 44, gap = 10, colW = 14, H = Math.max(280, Math.max(ins.length, outs.length) * (SLOT + gap) + TOP + 30);
    const sumIn = ins.reduce((s, x) => s + x[1], 0), sumOut = outs.reduce((s, x) => s + x[1], 0), max = Math.max(sumIn, sumOut) || 1;
    const lbl = k => k.startsWith('__other') ? `${k.slice(7)} other addresses` : titleOf(k);
    const sc = (H - TOP - 30 - gap * Math.max(ins.length, outs.length, 1)) / max;
    const ch = Math.max(4, max * sc), cx = W / 2 - colW / 2, cy = TOP + (H - TOP - 30 - ch) / 2;
    let svg = '', yL = TOP, yR = TOP, cInY = cy, cOutY = cy;
    const band = (x1, y1, x2, y2, h, cls) => `<path class="tv-band ${cls}" d="M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2} L${x2},${y2 + h} C${(x1 + x2) / 2},${y2 + h} ${(x1 + x2) / 2},${y1 + h} ${x1},${y1 + h} Z"></path>`;
    for (const [k, v] of ins) { const h = Math.max(2, v * sc);
      svg += band(220, yL, cx, cInY, h, 'in') + `<rect class="tv-node" x="206" y="${yL}" width="${colW}" height="${h}" rx="2"></rect>` +
        `<g ${k.startsWith('__') ? '' : `data-tvfocus="${e(k)}" class="tv-link" tabindex="0" role="button"`}><text x="198" y="${yL + h / 2 - 2}" text-anchor="end" class="tv-t1">${e(lbl(k))}</text>` +
        `<text x="198" y="${yL + h / 2 + 12}" text-anchor="end" class="tv-t2">${e(fmt(v) + ' ' + TV.asset)}</text></g>`; yL += Math.max(h, SLOT) + gap; cInY += h; }
    for (const [k, v] of outs) { const h = Math.max(2, v * sc);
      svg += band(cx + colW, cOutY, W - 220, yR, h, 'out') + `<rect class="tv-node" x="${W - 220}" y="${yR}" width="${colW}" height="${h}" rx="2"></rect>` +
        `<g ${k.startsWith('__') ? '' : `data-tvfocus="${e(k)}" class="tv-link" tabindex="0" role="button"`}><text x="${W - 198}" y="${yR + h / 2 - 2}" class="tv-t1">${e(lbl(k))}</text>` +
        `<text x="${W - 198}" y="${yR + h / 2 + 12}" class="tv-t2">${e(fmt(v) + ' ' + TV.asset)}</text></g>`; yR += Math.max(h, SLOT) + gap; cOutY += h; }
    svg += `<rect class="tv-centre" x="${cx}" y="${cy}" width="${colW}" height="${ch}" rx="3"></rect>` +
      `<text x="${W / 2}" y="22" text-anchor="middle" class="tv-t1">${e(titleOf(focus))}</text>`;
    return head + `<div class="tv-sankey"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Value flow for ${e(TV.asset)}: ${fmt(sumIn)} in from ${ins.length} senders, ${fmt(sumOut)} out to ${outs.length} receivers">${svg}</svg></div>
      <div class="ds-legend mt"><span><i style="background:var(--green)"></i>In: ${e(fmt(sumIn) + ' ' + TV.asset)} from ${ins.length} sender(s)</span><span><i style="background:var(--gold)"></i>Out: ${e(fmt(sumOut) + ' ' + TV.asset)} to ${outs.length} receiver(s)</span>${!outs.length ? `<span>No outgoing ${e(TV.asset)} on the canvas yet: use Expand out on the graph.</span>` : !ins.length ? `<span>No incoming ${e(TV.asset)} on the canvas yet: use Expand in on the graph.</span>` : ''}</div>`;
  }

  function timeline(list) {
    const dated = list.filter(t => t.timestamp).sort((a, b) => a.timestamp.localeCompare(b.timestamp));
    const head = `<div class="ds-panel-head"><div><h3>Timeline</h3><small class="hint">${dated.length.toLocaleString()} dated transfers on the canvas${list.length > dated.length ? `, ${list.length - dated.length} without a time from the source` : ''}</small></div></div>`;
    if (!dated.length) return head + '<div class="ds-empty">No dated transfers on the canvas yet.</div>';
    const days = new Map(); for (const t of dated) days.set(day(t.timestamp), (days.get(day(t.timestamp)) || 0) + 1);
    const dk = [...days.keys()], mx = Math.max(...days.values());
    const bars = `<div class="tv-days" role="img" aria-label="Transfers per day">${dk.map(d => `<div title="${e(d)}: ${days.get(d)} transfers"><span style="height:${Math.max(4, days.get(d) / mx * 100)}%"></span><small>${e(d.slice(5))}</small></div>`).join('')}</div>`;
    const ev = dated.slice(0, 200).map(t => `<li><button type="button" class="tv-ev" data-tvfocus="${e(tTo(t))}"><time>${e(when(t.timestamp))}</time>
      <b>${e(fmt(amt(t)) + ' ' + (t.asset || ''))}</b><span class="mono">${e(short(t.from_address))} → ${e(short(t.to_address))}</span></button></li>`).join('');
    return head + bars + `<ol class="tv-events" aria-label="Transfers in time order">${ev}</ol>` +
      (dated.length > 200 ? `<p class="hint">Showing the first 200 of ${dated.length.toLocaleString()}; narrow the date filters to see later transfers.</p>` : '');
  }

  function counterparties(list) {
    const assets = pickAsset(list), name = namer(list);
    const m = new Map();
    const row = id => m.get(id) || (m.set(id, {id, n: 0, inA: 0, outA: 0, first: '', last: ''}), m.get(id));
    for (const t of list) for (const [id, dir] of [[tFrom(t), 'out'], [tTo(t), 'in']]) {
      const r = row(id); r.n++; if (name(t) === TV.asset) r[dir === 'in' ? 'inA' : 'outA'] += amt(t);
      if (t.timestamp) { if (!r.first || t.timestamp < r.first) r.first = t.timestamp; if (t.timestamp > r.last) r.last = t.timestamp; }
    }
    const rows = [...m.values()].sort((a, b) => b.n - a.n);
    const head = `<div class="ds-panel-head"><div><h3>Counterparties</h3><small class="hint">${rows.length.toLocaleString()} addresses on the canvas. Received and sent are in ${e(TV.asset || 'the selected asset')}; transfers count every asset.</small></div>${assetPicker(assets)}</div>`;
    if (!rows.length) return head + '<div class="ds-empty">Start a canvas to list its counterparties.</div>';
    return head + `<div class="tablewrap"><table><thead><tr><th>Address</th><th>Network</th><th>Risk</th><th>Received</th><th>Sent</th><th>Transfers</th><th>First seen</th><th>Last seen</th><th></th></tr></thead><tbody>${
      rows.slice(0, 300).map(r => { const [net, a] = splitId(r.id);
        return `<tr><td><b>${e(titleOf(r.id))}</b><div class="mono hint">${e(short(a))}</div></td><td>${e(netName(net))}</td><td>${riskOf(r.id) || '<span class="hint">No label</span>'}</td>
          <td>${r.inA ? e(fmt(r.inA)) : '—'}</td><td>${r.outA ? e(fmt(r.outA)) : '—'}</td><td>${r.n}</td><td>${e(day(r.first) || '—')}</td><td>${e(day(r.last) || '—')}</td>
          <td><button type="button" class="btn secondary" data-tvfocus="${e(r.id)}">Show on graph</button></td></tr>`; }).join('')}</tbody></table></div>`;
  }

  function evidence(list) {
    const src = new Map(); for (const t of list) { const s = t.source || 'source not recorded'; src.set(s, (src.get(s) || 0) + 1); }
    const ret = list.map(t => t.retrieved_at).filter(Boolean).sort();
    const flagged = [...FC.nodes.values()].filter(n => (n.labels || []).length || /Confirmed|Potential/.test(n.sanctions || ''));
    const digest = (($('fcDigest') && $('fcDigest').textContent) || '').replace(/^Evidence digest\s*/i, '');
    return `<div class="ds-panel-head"><div><h3>Evidence</h3><small class="hint">What the canvas rests on. Labels and risk are investigative leads, not proof.</small></div></div>
      <div class="two"><div class="card"><h4 class="tv-h4">Data sources</h4>${src.size ? `<div class="ds-bars">${[...src.entries()].sort((a, b) => b[1] - a[1]).map(([s, n]) =>
        `<div class="ds-bar"><span>${e(s)}</span><div class="ds-bar-track"><div class="ds-bar-fill" style="width:${n / list.length * 100}%"></div></div><span class="ds-bar-value">${n.toLocaleString()}</span></div>`).join('')}</div>` : '<div class="ds-empty">No transfers on the canvas.</div>'}
        <p class="hint">Retrieved ${ret.length ? `${e(when(ret[0]))} – ${e(when(ret.at(-1)))}` : 'time not recorded'}.</p>
        ${digest ? `<p class="hint">Evidence digest: <span class="mono">${e(digest)}</span></p>` : ''}</div>
      <div class="card"><h4 class="tv-h4">Labelled and sanctioned addresses (${flagged.length})</h4>${flagged.length ? `<div class="ds-timeline">${flagged.slice(0, 60).map(n =>
        `<div><button type="button" class="tv-ev" data-tvfocus="${e(n.id)}"><b>${e(fcTitle(n))}</b> ${riskOf(n.id)}<span class="hint">${e([...new Set((n.labels || []).map(l => [l.category, l.source].filter(Boolean).join(' · ')))].join('; ') || n.sanctions || '')}</span></button></div>`).join('')}</div>`
        : '<div class="ds-empty">No labelled or sanctioned address on the canvas.</div>'}</div></div>`;
  }

  function render() {
    if (!$('tvHead')) return;
    const list = txs();
    $('tvStrip').innerHTML = strip(list);
    if (TV.tab === 'graph') return;
    const html = {sankey, timeline, counterparties, evidence}[TV.tab](list);
    $('tvPanel').innerHTML = html;
  }

  document.addEventListener('DOMContentLoaded', () => { const t = setInterval(() => { if (ready()) { clearInterval(t); mount(); } }, 200); setTimeout(() => clearInterval(t), 20000); });
  if (typeof window !== 'undefined') window.__traceviz = {setTab, render, TV, views: {strip, sankey, timeline, counterparties, evidence}};
})();
