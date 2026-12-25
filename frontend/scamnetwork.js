// AMLPro: scam network analysis page (multiple victims -> common destinations, payout splits).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let last = null;

  const ROLE = {victim: 'Victim wallet', intermediary: 'Wallet in between', common_destination: 'Shared destination', recipient: 'Repeated payout to'}, ROWS = 12;
  // The answer holds the transfers behind each shared destination; the page draws exactly those. Payouts come from a second, separate check.
  function graphModel(d) {
    const nodes = new Map((d.infrastructure_graph?.nodes || []).map(n => [n.address, {...n}])), edges = new Map();
    const add = (from, to, x, kind) => { const k = from + '|' + to + '|' + kind, g = edges.get(k) || {from, to, kind, items: [], times: 0}; if (x.tx_hash) g.items.push(x); g.times += x.times || 1; edges.set(k, g); };
    for (const x of d.infrastructure_graph?.edges || []) add(x.from, x.to, x, 'seen');
    for (const p of d.profit_sharing || []) for (const [a, n] of Object.entries(p.recipients || {})) { if (!nodes.has(p.address)) continue; if (!nodes.has(a)) nodes.set(a, {address: a, role: 'recipient'}); add(p.address, a, {times: n}, 'payout'); }
    return {nodes: [...nodes.values()], edges: [...edges.values()]};
  }
  function graphHtml(d, picked) {
    const g = graphModel(d); if (!g.nodes.length) return '';
    const cols = ['victim', 'intermediary', 'common_destination', 'recipient'].map(r => g.nodes.filter(n => n.role === r)).filter(c => c.length), at = new Map(), left = cols.reduce((n, c) => n + Math.max(0, c.length - ROWS), 0);
    const rows = Math.min(ROWS, Math.max(...cols.map(c => c.length))), W = 760, H = rows * 50 + 34, step = cols.length > 1 ? (W - 160) / (cols.length - 1) : 0;
    cols.forEach((c, i) => c.slice(0, ROWS).forEach((n, j) => at.set(n.address, [i * step, 30 + (rows - Math.min(ROWS, c.length)) * 25 + j * 50])));
    const lines = g.edges.filter(x => at.has(x.from) && at.has(x.to)).map(x => { const [a, b] = at.get(x.from), [c, f] = at.get(x.to), back = c <= a, x1 = back ? a + 80 : a + 160, x2 = back ? c + 80 : c;
      return `<path d="M${x1} ${b + 18} C${(x1 + x2) / 2 + (back ? 90 : 0)} ${b + 18} ${(x1 + x2) / 2 + (back ? 90 : 0)} ${f + 18} ${x2} ${f + 18}" class="sn-edge ${x.kind}${picked && (x.from === picked || x.to === picked) ? ' on' : ''}"><title>${e(short(x.from))} to ${e(short(x.to))}: ${e(x.times)} ${x.kind === 'seen' ? 'traced transfer(s)' : 'payout(s) in a fixed split'}</title></path>`; }).join('');
    const boxes = g.nodes.filter(n => at.has(n.address)).map(n => { const [x, y] = at.get(n.address);
      return `<g class="sn-node ${n.role}" role="button" tabindex="0" data-sn-node="${e(n.address)}" aria-pressed="${n.address === picked}" aria-label="${e(ROLE[n.role])} ${e(n.address)}" transform="translate(${x} ${y})"><rect width="160" height="38" rx="8"></rect><text x="10" y="16" class="t">${e(ROLE[n.role])}</text><text x="10" y="30" class="a">${e(short(n.address))}</text></g>`; }).join('');
    return `<div class="sectionhead"><h2 style="font-size:15px">Relationship graph</h2><span class="hint"><i class="sn-key"></i> traced transfer &nbsp; <i class="sn-key payout"></i> repeated payout split, a pattern and not proof</span></div><div class="sn-graph"><div class="sn-scroll" tabindex="0" role="region" aria-label="Relationship graph, scrolls sideways"><svg viewBox="-2 0 ${W + 4} ${H}" role="group" aria-label="Victim wallets and the wallets that received their funds">${lines}${boxes}</svg></div><div class="sn-pick" id="snPick" aria-live="polite">${pickHtml(d, picked)}</div></div>` +
      (left ? `<p class="hint">${left} more wallet(s) are not drawn; the lists below hold all of them.</p>` : '');
  }
  function pickHtml(d, a) {
    const g = graphModel(d), n = g.nodes.find(x => x.address === a), c = (d.common_destinations || []).find(x => x.address === a);
    if (!n) return '<p class="hint">Select a wallet in the graph to see why it is there.</p>';
    const flow = (list, word, other) => list.length ? `<p><b>${word}</b></p><ul class="as-list">${list.slice(0, 6).map(x => `<li>${addrLink(d.network, x[other])}${x.kind === 'payout' ? ` <span class="hint">${e(x.times)} payout(s) in a fixed split</span>` : ''}${x.items.slice(0, 3).map(t => `<br>${txLink(d.network, t.tx_hash)} <span class="hint">${e(t.amount)} ${e(t.asset)} · ${e(fmtTime(t.timestamp))}</span>`).join('')}</li>`).join('')}</ul>${list.length > 6 ? `<p class="hint">+${list.length - 6} more in the lists below</p>` : ''}` : '';
    return `<h3>${e(ROLE[n.role])}</h3><p>${addrLink(d.network, a)}</p>` + (c ? `<p><span class="badge ${c.confidence === 'Medium' ? 'b-warn' : ''}">${e(c.confidence)} confidence</span> ${e(c.confidence_basis)}</p>${c.labels.length ? `<p class="hint">Labels: ${e(c.labels.map(l => l.label).join(', '))}</p>` : '<p class="hint">No label is known for this wallet.</p>'}` : '') +
      flow(g.edges.filter(x => x.to === a), 'Received from', 'from') + flow(g.edges.filter(x => x.from === a), 'Sent to', 'to');
  }
  globalThis.scamNetworkUi = {graphModel, graphHtml, pickHtml, render: d => render(d)};

  function render(d) {
    const net = d.network;
    const common = d.common_destinations.map(c => `<details class="ind ${c.confidence !== 'Low' ? 'on' : ''}"><summary>${addrLink(net, c.address)} — reached from ${c.victims_reaching} victims ` +
      `<span class="badge ${c.confidence === 'Medium' ? 'b-warn' : ''}">${e(c.confidence)} confidence</span></summary>` +
      `<p><b>Position in the flow:</b> ${e(c.position_in_flow)} · hops ${e(c.hops.join(', '))}</p>` +
      (c.labels.length ? `<p><b>Labels:</b> ${e(c.labels.map(l => `${l.label} (${l.category}, ${l.classification})`).join('; '))}</p>` : '') +
      (c.flagged ? `<p><b>Sanctions / risk:</b> ${e(c.sanctions)}</p>` : '') +
      `<p><b>Confidence basis:</b> ${e(c.confidence_basis)}</p><p><b>Alternative explanations:</b> ${e(c.alternative_explanations.join(' '))}</p>` +
      Object.entries(c.evidence).map(([v, steps]) => `<p class="hint">From victim ${addrLink(net, v)}: ` +
        steps.map(s => `${txLink(net, s.tx_hash)} (${e(s.amount)} ${e(s.asset)})`).join(' → ') + '</p>').join('') + '</details>').join('');
    const failed = d.profit_sharing.filter(p => p.error);
    const pay = d.profit_sharing.filter(p => p.splits).map(p => `<details class="ind on" open><summary>Repeated payout split ${e(p.splits.join(', '))} from ${addrLink(net, p.address)} ` +
      `<span class="badge b-warn">${e(p.confidence)} confidence</span></summary><p>${e(p.description)}</p>` +
      `<p><b>Recipients:</b> ${Object.entries(p.recipients).map(([a, n]) => `${addrLink(net, a)} (${n}×)`).join(', ')}</p>` +
      `<p><b>Transactions:</b> ${p.supporting_transactions.map(h => txLink(net, h)).join(', ')}</p></details>`).join('');
    $('snResult').innerHTML = `<div class="message success">${e(d.summary)}</div><div id="snGraph" class="mt">${graphHtml(d, d.common_destinations[0]?.address)}</div>` +
      `<h2 style="font-size:15px" class="mt">Common destinations</h2>` + (common || '<div class="empty">No wallet received funds from two or more victims in the traced range.</div>') +
      `<h2 style="font-size:15px" class="mt">Profit sharing</h2>` + (failed.length ? `<div class="message error">The payouts of ${failed.map(p => addrLink(net, p.address)).join(', ')} could not be read, so nothing is known about them.</div>` : '') + (pay || (failed.length ? '' : '<div class="empty">No repeated payout splits found from the common destinations.</div>')) +
      `<h2 style="font-size:15px" class="mt">Per victim</h2>` + table(['Victim', 'Addresses', 'Transfers', 'Exposures', 'Truncated'],
        Object.entries(d.per_victim).map(([v, x]) => [addrLink(net, v), e(x.addresses), e(x.transfers), e(x.exposures), x.truncated ? 'Yes' : 'No'])) +
      (d.data_gaps.length ? `<div class="message mt">${d.data_gaps.map(e).join('<br>')}</div>` : '') +
      `<p class="hint">${e(d.disclaimer)} · ${e(d.methodology_version)}</p>`;
  }

  async function go(ev) {
    ev.preventDefault();
    const victims = $('snVictims').value.split(/[\s,;]+/).map(x => x.trim()).filter(Boolean);
    const b = $('snGo'); b.disabled = true; b.textContent = 'Tracing every victim…';
    $('snResult').innerHTML = '<div class="message">Tracing forward from each victim. This can take a minute on free data sources.</div>';
    try {
      last = await api('/api/v1/intel/scam-network', {method: 'POST', body: JSON.stringify({network: $('snNet').value, victims,
        max_hops: Number($('snHops').value), max_addresses_per_victim: Number($('snMax').value), asset: $('snAsset').value.trim() || null,
        date_from: $('snFrom').value || null, date_to: $('snTo').value || null})});
      render(last); $('snJson').classList.remove('hidden');
    } catch (err) { $('snResult').innerHTML = `<div class="message error">The analysis did not finish, so nothing is known about shared wallets. ${e(err.message)}</div>`; }
    finally { b.disabled = false; b.textContent = 'Analyse'; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('snForm').addEventListener('submit', go);
    const pick = ev => {
      const n = ev.target.closest('[data-sn-node]'); if (!n || !last) return;
      ev.preventDefault(); $('snGraph').innerHTML = graphHtml(last, n.dataset.snNode);
      $('snGraph').querySelector('[aria-pressed="true"]')?.focus({preventScroll: true});
    };
    $('snResult').addEventListener('click', pick);
    $('snResult').addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') pick(ev); });
    $('snJson').addEventListener('click', () => last && download(`amlpro-scam-network-${last.network}.json`, JSON.stringify(last, null, 2), 'application/json', 'scam_analysis'));
    const onPage = () => { if ((location.hash || '').slice(1) === 'scam' && !$('snNet').options.length) fillNetworkSelect('snNet', false); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length) { clearInterval(wait); onPage(); } }, 500);
  });
})();
