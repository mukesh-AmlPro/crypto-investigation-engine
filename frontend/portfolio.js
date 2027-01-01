// AMLPro S4.14.01: the same EVM address on every EVM network. Runs only when asked; values come from the server.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  // The price source is named and linked wherever a price is shown (credit promised to DefiLlama, 2027-01-01).
  const priceSource = s => s && typeof s === 'object' ? (/^https:\/\//i.test(String(s.website || s.url || '')) ? `<a href="${e(s.website || s.url)}" target="_blank" rel="noopener noreferrer">${e(s.name)}</a>` : e(s.name)) : e(s || 'unknown');
  const usd = v => v == null ? '—' : '$' + String(v).replace(/\B(?=(\d{3})+(?!\d))(?=[^.]*\.)/g, ',');
  let seq = 0;
  const HEAD = '<div class="sectionhead"><div><h2>Same address on other networks</h2><small>Balance and use on every EVM network that AMLPro reads</small></div>' +
    '<button class="btn secondary" type="button" data-portfolio>Check all networks</button></div>';

  // S4.14.01: other tokens, apart from the value: names are what each contract says, not priced, often spam.
  function otherHtml(o) {
    if (!o || o.state === 'not_offered') return '';
    if (o.state !== 'read') return '<div class="hint">Other tokens: unknown (the explorer did not answer)</div>';
    if (!o.count) return '';
    const items = (o.items || []).map(t => `${e(t.amount)} ${e(t.asset)}${t.decimals_known === false ? ' (raw units)' : ''} <span class="mono hint" title="${e(t.contract)}">${e(String(t.contract).slice(0, 10))}…</span>`);
    return `<details class="hint"><summary>${e(o.count)} other token${o.count === 1 ? '' : 's'}, not priced</summary>${items.join('<br>')}` +
      `${o.count > items.length ? `<br>${e(o.count - items.length)} more not shown` : ''}<br>${e(o.note)}</details>`;
  }

  function html(d) {
    const seen = d.networks.filter(n => n.state !== 'empty'), empty = d.networks.filter(n => n.state === 'empty');
    return `<p><b>Used on ${e(d.counts.used)} of ${e(d.networks_checked)} networks.</b> ${d.counts.unknown ? `<b>${e(d.counts.unknown)} did not answer, so they are unknown.</b> ` : ''}` +
      `${d.total_usd == null ? 'No value available.' : `Value of the coins read here: ${e(usd(d.total_usd))}${d.total_is_partial ? ' (partly unknown)' : ''}.`} <span class="hint">Prices: ${priceSource(d.prices.source)}. Read ${e(fmtTime(d.retrieved_at))}.</span></p>` +
      (d.prices.error ? `<p class="hint">${e(d.prices.error)}</p>` : '') +
      (seen.length ? '<div class="tablewrap">' + table(['Network', 'Held', 'Value now', 'Sent transactions', 'Type', ''], seen.map(n => [e(n.network_name),
        (n.assets.map(a => `${e(a.amount)} ${e(a.asset)}`).join('<br>') || (n.missing.length ? '' : 'nothing')) + (n.missing.length ? `<div class="hint">Not read: ${e(n.missing.join(', '))}</div>` : '') + otherHtml(n.other_tokens),
        e(usd(n.usd_value)), n.transactions_sent == null ? 'unknown' : e(n.transactions_sent), e(n.kind || 'unknown'),
        `<button class="btn secondary sm" type="button" data-portfolio-open="${e(n.network)}">Open</button>`])) + '</div>' : '') +
      (empty.length ? `<p class="hint">No balance and nothing sent: ${e(empty.map(n => n.network_name).join(', '))}.</p>` : '') + `<p class="hint">${e(d.note)} Uses one wallet search.</p>`;
  }

  globalThis.portfolioFor = function (network, address) {
    const box = $('wPortfolio'), run = ++seq;
    if (!box) return;
    box.classList.toggle('hidden', NET_BY[network]?.family !== 'EVM');
    box.innerHTML = HEAD + '<div data-out></div>';
    box.onclick = async ev => {
      const open = ev.target.closest('[data-portfolio-open]'), button = ev.target.closest('[data-portfolio]');
      if (open) { $('walletNetwork').value = open.dataset.portfolioOpen; $('walletAddress').value = address; $('walletGo').click(); return; }
      if (!button) return;
      const out = box.querySelector('[data-out]');
      button.disabled = true; out.innerHTML = '<p class="hint">Asking every network…</p>';
      let text;
      try { text = html(await api('/api/v1/intel/portfolio/' + encodeURIComponent(address))); }
      catch (err) { text = `<div class="message error">${e(err.message)}</div>`; }
      if (run === seq) { out.innerHTML = text; button.disabled = false; }
    };
  };
  globalThis.portfolioHtml = html;
})();
