// AMLPro S12.21.09: the newest saved graph of the signed-in person as a small picture on the Overview. It draws only what was saved; nothing is looked up.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';'), COLS = 5, ROWS = 4;
  const bad = n => /Confirmed|Potential/.test(n.sanctions?.classification || n.sanctions || '') || (n.labels || []).some(l => /sanction|scam|hack|theft|ransom|mixer|phish|fraud|darknet/i.test(l?.category || ''));
  // Two kinds of graph are saved: from the canvas (nodes with an id, transfers) and from the trace (nodes with an address, edges).
  function model(graph) {
    const key = n => n.id || n.address, nodes = new Map((graph?.nodes || []).filter(key).map(n => [key(n), n])), edges = new Map(), step = new Map();
    const end = v => nodes.has(v) ? v : [...nodes.keys()].find(k => k === `${graph.network}|${v}`);
    for (const t of graph?.transfers || graph?.edges || []) { const a = end(t.from), b = end(t.to); if (!a || !b || a === b) continue; const k = a + '>' + b; edges.set(k, {a, b, times: (edges.get(k)?.times || 0) + 1}); }
    const seed = nodes.has(graph?.seed) ? graph.seed : [...nodes].find(([, n]) => n.role === 'seed')?.[0] || nodes.keys().next().value;
    if (!seed) return null;
    step.set(seed, 0);   // steps from the start, along the transfers in either direction
    for (let queue = [seed]; queue.length;) { const at = queue.shift(); for (const {a, b} of edges.values()) for (const [x, y, d] of [[a, b, 1], [b, a, -1]]) if (x === at && !step.has(y)) { step.set(y, step.get(at) + d); queue.push(y); } }
    return {nodes, edges: [...edges.values()], step, seed};
  }
  function flowHtml(graph) {
    const m = model(graph); if (!m) return '';
    const order = [...new Set(m.step.values())].sort((a, b) => a - b), zero = order.indexOf(0), from = Math.max(0, Math.min(zero - 1, order.length - COLS)), shown = order.slice(from, from + COLS), at = new Map();
    const cols = shown.map(s => [...m.step].filter(([, v]) => v === s).map(([k]) => k).sort((x, y) => bad(m.nodes.get(y)) - bad(m.nodes.get(x)))), rows = Math.min(ROWS, Math.max(...cols.map(c => c.length))), W = 760, H = rows * 58 + 16, gap = cols.length > 1 ? (W - 140) / (cols.length - 1) : 0;
    cols.forEach((c, i) => c.slice(0, ROWS).forEach((k, j) => at.set(k, [cols.length > 1 ? i * gap : (W - 140) / 2, 12 + (rows - Math.min(ROWS, c.length)) * 29 + j * 58])));
    const lines = m.edges.filter(x => at.has(x.a) && at.has(x.b)).map(({a, b, times}) => { const [x1, y1] = at.get(a), [x2, y2] = at.get(b), back = x2 <= x1, s = back ? x1 : x1 + 140, t = back ? x2 + 140 : x2;
      return `<path class="sn-edge" marker-end="url(#ovArrow)" d="M${s} ${y1 + 20} C${(s + t) / 2} ${y1 + 20} ${(s + t) / 2} ${y2 + 20} ${t} ${y2 + 20}"><title>${times} transfer(s)</title></path>`; }).join('');
    const boxes = [...at].map(([k, [x, y]]) => { const n = m.nodes.get(k), a = n.address || String(k).split('|').pop(), red = bad(n), net = n.network || graph.network, name = (n.labels || []).map(l => typeof l === 'string' ? l : l?.label).find(Boolean);
      return `<g class="sn-node ov${red ? ' bad' : k === m.seed ? ' common_destination' : ''}" transform="translate(${x} ${y})"${net ? ` role="button" tabindex="0" data-investigate="${e(a)}" data-net="${e(net)}"` : ''} aria-label="${e((k === m.seed ? 'Start wallet ' : red ? 'Wallet with a risk label ' : 'Wallet ') + a + (name ? ', ' + name : ''))}"><rect width="140" height="40" rx="8"></rect><text x="10" y="17">${e(name ? String(name).slice(0, 20) : k === m.seed ? 'Start' : red ? 'Risk label' : 'Wallet')}</text><text x="10" y="32">${e(short(a))}</text></g>`; }).join('');
    const left = m.nodes.size - at.size;
    return `<div class="sn-scroll" tabindex="0" role="region" aria-label="Fund flow, scrolls sideways"><svg viewBox="-2 0 ${W + 4} ${H}" role="group" aria-label="Saved fund flow"><defs><marker id="ovArrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" class="sn-head"></path></marker></defs>${lines}${boxes}</svg></div>` +
      `<p class="hint">${m.nodes.size} wallet(s), ${(graph.transfers || graph.edges || []).length} transfer(s)${left ? `; ${left} wallet(s) are not drawn here` : ''}. Gold is the start, red has a risk label or a sanctions match. A wallet without a label is not a safe wallet.</p>`;
  }
  async function latest() {
    let list; try { list = (await api('/api/v1/workspace/investigations')).items || []; } catch { return '<p class="message error">Your saved investigations could not be loaded, so no graph is shown.</p>'; }
    if (!list.length) return '<div class="ds-empty">No saved graph yet. <a class="link" href="#flow">Start a trace</a> and save the canvas; the newest one is shown here.</div>';
    for (const x of list.slice(0, 3)) {   // some saved items hold a wallet profile and no graph
      let item; try { item = await api('/api/v1/workspace/investigations/' + encodeURIComponent(x.id)); } catch { return '<p class="message error">The newest saved investigation could not be loaded.</p>'; }
      const html = flowHtml(item.graph && {network: item.network, ...item.graph});
      if (html) return `<p><b>${e(item.title)}</b> <span class="hint">${e(typeof netName === 'function' ? netName(item.network) : item.network)} · saved ${e(fmtTime(item.updated_at))}</span> <a class="link" href="#investigations">All saved</a></p>${html}`;
    }
    return '<div class="ds-empty">Your newest saved investigations hold no graph. <a class="link" href="#flow">Start a trace</a> and save the canvas.</div>';
  }
  globalThis.platformViz = {model, flowHtml, latest};
  document.addEventListener('keydown', ev => { const n = ev.target.closest?.('.sn-node.ov[data-investigate]'); if (n && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); n.dispatchEvent(new MouseEvent('click', {bubbles: true})); } });
})();
