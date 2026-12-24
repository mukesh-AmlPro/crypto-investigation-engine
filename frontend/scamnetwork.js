// AMLPro: scam network analysis page (multiple victims -> common destinations, payout splits).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let last = null;

  function render(d) {
    const net = d.network;
    const common = d.common_destinations.map(c => `<details class="ind ${c.confidence !== 'Low' ? 'on' : ''}"><summary>${addrLink(net, c.address)} — reached from ${c.victims_reaching} victims ` +
      `<span class="badge ${c.confidence === 'Medium' ? 'b-warn' : 'b-ok'}">${e(c.confidence)} confidence</span></summary>` +
      `<p><b>Position in the flow:</b> ${e(c.position_in_flow)} · hops ${e(c.hops.join(', '))}</p>` +
      (c.labels.length ? `<p><b>Labels:</b> ${e(c.labels.map(l => `${l.label} (${l.category}, ${l.classification})`).join('; '))}</p>` : '') +
      (c.flagged ? `<p><b>Sanctions / risk:</b> ${e(c.sanctions)}</p>` : '') +
      `<p><b>Confidence basis:</b> ${e(c.confidence_basis)}</p><p><b>Alternative explanations:</b> ${e(c.alternative_explanations.join(' '))}</p>` +
      Object.entries(c.evidence).map(([v, steps]) => `<p class="hint">From victim ${addrLink(net, v)}: ` +
        steps.map(s => `${txLink(net, s.tx_hash)} (${e(s.amount)} ${e(s.asset)})`).join(' → ') + '</p>').join('') + '</details>').join('');
    const pay = d.profit_sharing.filter(p => p.splits).map(p => `<details class="ind on" open><summary>Repeated payout split ${e(p.splits.join(', '))} from ${addrLink(net, p.address)} ` +
      `<span class="badge b-warn">${e(p.confidence)} confidence</span></summary><p>${e(p.description)}</p>` +
      `<p><b>Recipients:</b> ${Object.entries(p.recipients).map(([a, n]) => `${addrLink(net, a)} (${n}×)`).join(', ')}</p>` +
      `<p><b>Transactions:</b> ${p.supporting_transactions.map(h => txLink(net, h)).join(', ')}</p></details>`).join('');
    $('snResult').innerHTML = `<div class="message success">${e(d.summary)}</div>` +
      `<h2 style="font-size:15px" class="mt">Common destinations</h2>` + (common || '<div class="empty">No wallet received funds from two or more victims in the traced range.</div>') +
      `<h2 style="font-size:15px" class="mt">Profit sharing</h2>` + (pay || '<div class="empty">No repeated payout splits found from the common destinations.</div>') +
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
    $('snJson').addEventListener('click', () => last && download(`amlpro-scam-network-${last.network}.json`, JSON.stringify(last, null, 2), 'application/json', 'scam_analysis'));
    const onPage = () => { if ((location.hash || '').slice(1) === 'scam' && !$('snNet').options.length) fillNetworkSelect('snNet', false); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length) { clearInterval(wait); onPage(); } }, 500);
  });
})();
