// AMLPro: how much of the traced money can have reached each destination, as a range and under stated accounting rules (roadmap S3.13.01).
'use strict';
(function () {
  const RULES = {fifo: 'First in, first out', lifo: 'Last in, first out', pro_rata: 'Equal share (pro rata)'};
  const ENDS = {service: 'Shared service: the calculation ends here, because the money of many customers is pooled.', burn: 'Mint or burn address: the calculation ends here.',
    start: 'Back in the start wallet. If it was sent out again, it counts again.', not_opened: 'The trace did not open this wallet, so the money is not followed further.',
    unread: 'The history of this wallet could not be read, so the money is not followed further.', outside: 'Left out of the trace by its filters or limits, so the money is not followed further.',
    full: 'Still in this wallet at the time of the trace.', open: 'Still in this wallet, or moved on in older transfers that were not read.',
    gap: 'Still in this wallet, or moved on in transfers that were not read.', passed: 'What reached this wallet, whatever happened to it later.'};
  const NAMES = {fees: 'Network fees', no_address: 'An output without an address', rest: 'All other places together'};
  const LEFT = {unsettled: 'failed or not yet confirmed', without_time: 'without a time', without_amount: 'without a readable amount'};
  const few = (list, total) => list.join(', ') + (total > list.length ? ` and ${esc(total - list.length)} more` : '');

  function place(r, asset, network) {
    const wallet = r.address ? short(r.address) : NAMES[r.kind] + (r.count ? ` (${r.count})` : '');
    const range = r.at_least === r.at_most ? r.at_most : `${r.at_least} to ${r.at_most}`;
    const missing = Object.entries(r.not_given_because || {});
    return `<details class="ind"><summary style="flex-wrap:wrap;overflow-wrap:anywhere">${r.kind === 'kept' ? 'Kept: ' : ''}${esc(wallet)}${(r.labels || []).length ? ` (${esc(r.labels.join(', '))})` : ''}${r.flagged ? ' <span class="badge b-bad">Flagged</span>' : ''} <b>${esc(range)} ${esc(asset)}</b></summary>` +
      (r.address ? `<p>${addrLink(network, r.address)} ${esc(ENDS[r.end] || '')}</p>` : '') +
      `<div class="kv" style="grid-template-columns:repeat(auto-fit,minmax(130px,1fr))">` + [['At least', r.at_least], ...Object.entries(RULES).map(([k, name]) => [name, r.rules[k]]), ['At most', r.at_most]]
        .map(([name, v]) => `<div><small>${esc(name)}</small><b>${v == null ? 'Cannot be given' : esc(v)}</b></div>`).join('') + '</div>' +
      `<p>${esc(r.why)}</p>` + missing.map(([k, wallets]) => `<p>${esc(RULES[k])} cannot be given. Not read in full: ${wallets.map(w => w.startsWith('tx:') ? txLink(network, w.slice(3)) : addrLink(network, w)).join(', ')}.</p>`).join('') +
      (r.mixed_in_count ? `<p>Other money of this asset was, or may have been, in: ${few(r.mixed_in.map(w => addrLink(network, w)), r.mixed_in_count)}.</p>` : '') +
      (r.address && r.end !== 'start' ? `<p><button type="button" class="btn secondary" data-review="${esc(r.address)}">Review this finding</button></p>` : '') +
      (r.transaction_count ? `<p>Last step: ${few(r.transactions.map(h => txLink(network, h)), r.transaction_count)}.</p>` : '') + '</details>';
  }

  function assetHtml(a, network) {
    const title = `<h3 style="font-size:15px;margin:14px 0 6px;overflow-wrap:anywhere">${esc(a.asset)}</h3>` + (a.contract ? `<p class="hint" style="overflow-wrap:anywhere">Contract ${esc(a.contract)}</p>` : '');
    if (!a.destinations) return title + `<p>${esc(a.message)}</p>`;
    const stopped = Object.entries(a.totals).filter(([, t]) => t.not_given !== '0'), left = Object.entries(a.left_out);
    return title + `<p>The start wallet sent <b>${esc(a.traced)} ${esc(a.asset)}</b> in ${esc(a.transactions)} transaction${a.transactions === 1 ? '' : 's'}. It was followed through ${esc(a.wallets_followed)} opened wallet${a.wallets_followed === 1 ? '' : 's'}.</p>` +
      (a.start_read_in_full ? '' : '<p>The start wallet itself was not read in full, so it may have sent more than this.</p>') +
      (a.passed || []).map(r => place(r, a.asset, network)).join('') + (a.passed?.length ? '<p class="hint">The rows below show where the money was at the end. Together they hold all of it.</p>' : '') +
      a.destinations.map(r => place(r, a.asset, network)).join('') +
      stopped.map(([k, t]) => `<p>${esc(RULES[k])}: ${esc(t.given)} ${esc(a.asset)} could be placed and ${esc(t.not_given)} could not.</p>`).join('') +
      (a.limited_wallets.length ? `<details><summary>Wallets on the way that were not read in full (${esc(a.wallets_not_read_in_full)})</summary>` +
        a.limited_wallets.map(w => `<p>${addrLink(network, w.address)} ${esc(w.reason || '')}</p>`).join('') + '</details>' : '') +
      (left.length ? `<p class="hint">Records left out: ${left.map(([k, n]) => `${esc(n)} ${esc(LEFT[k] || k)}`).join(', ')}.</p>` : '') +
      (a.fees_not_taken_off ? '<p class="hint">Network fees are not taken off, so kept amounts can be slightly too high.</p>' : '');
  }

  function html(f, network) {
    const head = '<h2 style="font-size:16px;margin:18px 0 4px">How much of the money can have arrived</h2>';
    if (!f) return head + '<p class="hint">Not available for a saved trace. Run the trace again to see it.</p>';
    if (!f.available) return head + `<p class="hint">${esc(f.reason)}</p>`;
    return head + '<p>When traced money enters a wallet that also holds other money, nobody can tell from the chain which of it left. So there is a range, and one figure for each accounting rule. No figure is the true one.</p>' +
      f.assets.map(a => assetHtml(a, network)).join('') + (f.assets_not_calculated ? `<p class="hint">${esc(f.assets_not_calculated)} more assets were not calculated. Name an asset in the trace form to see it.</p>` : '') +
      `<p class="hint">${esc(f.note)}</p>`;
  }
  function show(trace) { const box = document.getElementById('gRange'); if (box) box.innerHTML = html(trace.fund_flow, trace.network); }
  // The same figures for one wallet, next to the path that leads to it. Which rule gives which amount, and why a rule gives none.
  function forWallet(trace, address) {
    const f = trace.fund_flow, rows = f?.available ? f.assets.flatMap(a => [...(a.passed || []), ...(a.destinations || [])].filter(r => r.address === address).map(r => ({...r, asset: a.asset}))) : [];
    if (!rows.length) return `<p class="hint">No amount per accounting rule for this wallet${f && !f.available ? `: ${esc(f.reason)}` : f ? ', because no traced money was followed to it' : ' in a saved trace'}.</p>`;
    return table(['Asset', 'What', 'At least', ...Object.values(RULES), 'At most'], rows.map(r => [esc(r.asset), r.kind === 'kept' ? 'Kept at the end' : 'Reached it', esc(r.at_least),
      ...Object.keys(RULES).map(k => r.rules[k] == null ? 'Cannot be given' : esc(r.rules[k])), esc(r.at_most)])) + '<p class="hint">Each rule is a way to count, not what happened. The wallet’s own row in “How much of the money can have arrived” lists the transactions.</p>';
  }
  globalThis.fundRange = {html, show, forWallet};
})();
