// AMLPro: address screening page (section 15).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let last = null, lastTx = null;
  const cls = s => ({'Official Sanctions Match': 'b-bad', 'Verified Illicit Attribution': 'b-bad', 'High-Risk Exposure': 'b-bad',
                     'Suspicious / Under Review': 'b-warn', 'Insufficient Data': 'b-warn'}[s] || 'b-ok');

  function render(d) {
    const net = d.network;
    const counts = Object.entries(d.counts).filter(([, n]) => n).map(([k, n]) => `<span class="badge ${cls(k)}">${e(k)}: ${n}</span>`).join(' ');
    $('scResult').innerHTML = `<p>${counts || 'No valid addresses.'}</p>` +
      (d.invalid.length ? `<div class="message error">${d.invalid.map(i => `${e(i.address)}: ${e(i.reason)}`).join('<br>')}</div>` : '') +
      d.results.map(r => `<details class="ind ${r.status_rank <= 3 ? 'on' : ''}"><summary>${addrLink(net, r.address, r.address)} <span class="badge ${cls(r.status)}">${e(r.status)}</span></summary>` +
        `<p><b>Why:</b> ${e(r.reasons.join(' '))}</p>` +
        `<p><b>Sanctions:</b> ${e(r.sanctions.classification)}` + (r.sanctions.confirmed.length ? ` — ${e(r.sanctions.confirmed.map(m => m.entity_name + ' (' + m.source + ')').join('; '))}` : '') +
        (r.sanctions.dataset_version && r.sanctions.dataset_version.retrieved_at ? ` · dataset retrieved ${e(fmtTime(r.sanctions.dataset_version.retrieved_at))}` : '') + '</p>' +
        (r.labels.length ? '<p><b>Labels (with source reliability):</b></p>' + table(['Label', 'Category', 'Classification', 'Source', 'Reviewed'], r.labels.map(l => [e(l.label), e(l.category), e(l.classification),
          l.source_url ? `<a class="link" href="${e(l.source_url)}" target="_blank" rel="noopener">${e(l.source)}</a>` : e(l.source), e(fmtTime(l.last_reviewed))])) : '<p class="hint">No labels for this address.</p>') +
        (r.direct_exposure.length ? '<p><b>Direct exposure:</b></p>' + table(['Counterparty', 'Sanctions', 'Labels', 'Transactions'], r.direct_exposure.map(x => [addrLink(net, x.address), e(x.sanctions),
          e(x.labels.map(l => l.label).join(', ') || '—'), x.transactions.map(h => txLink(net, h)).join(', ')])) : '') +
        (r.indirect_exposure.length ? '<p><b>Indirect exposure:</b></p>' + table(['Address', 'Hop', 'Path'], r.indirect_exposure.map(x => [addrLink(net, x.address), e(x.hop), e((x.path || []).map(short).join(' → '))])) : '') +
        (r.data_gaps.length ? `<p class="hint"><b>Data gaps:</b> ${e(r.data_gaps.join(' '))}</p>` : '') +
        `<p class="hint">Screened ${e(fmtTime(r.freshness.screened_at))}</p></details>`).join('') +
      `<p class="hint">${e(d.note)} ${e(d.indirect_note || '')} · ${e(d.methodology_version)}</p>`;
  }

  function csv() {
    const q = v => '"' + String(v ?? '').replaceAll('"', '""') + '"';
    const rows = [['network', 'address', 'status', 'reasons', 'sanctions', 'labels', 'direct_exposure', 'data_gaps', 'screened_at']]
      .concat(last.results.map(r => [r.network, r.address, r.status, r.reasons.join(' '), r.sanctions.classification,
        r.labels.map(l => `${l.label} [${l.classification}; ${l.source}]`).join(' | '), r.direct_exposure.map(x => x.address).join(' '),
        r.data_gaps.join(' '), r.freshness.screened_at]));
    download(`amlpro-screening-${last.network}.csv`, rows.map(r => r.map(q).join(',')).join('\n'), 'text/csv');
  }

  function transactionCsv() {
    if (!lastTx) return;
    const q = v => '"' + String(v ?? '').replaceAll('"', '""') + '"';
    const rows = [['network', 'tx_hash', 'address', 'status', 'reasons', 'sanctions', 'labels', 'screened_at']]
      .concat(lastTx.results.map(r => [r.network, lastTx.tx_hash, r.address, r.status, r.reasons.join(' '),
        r.sanctions.classification, r.labels.map(l => l.label + ' [' + l.classification + '; ' + l.source + ']').join(' | '),
        r.freshness.screened_at]));
    download('amlpro-transaction-screening-' + lastTx.network + '.csv',
      rows.map(row => row.map(q).join(',')).join('\\n'), 'text/csv');
  }

  async function goTransaction(ev) {
    ev.preventDefault();
    const network = $('scTxNet').value, txHash = $('scTxHash').value.trim();
    const button = $('scTxGo'); button.disabled = true; button.textContent = 'Screening…';
    lastTx = null; $('scTxCsv').classList.add('hidden');
    $('scTxResult').innerHTML = '<p class="hint">Retrieving transaction and screening participants…</p>';
    try {
      const d = await api('/api/v1/intel/screen/transaction', {
        method: 'POST', body: JSON.stringify({network, tx_hash: txHash})
      });
      lastTx = d; $('scTxCsv').classList.remove('hidden');
      const counts = Object.entries(d.counts).filter(([, n]) => n)
        .map(([k, n]) => '<span class="badge ' + cls(k) + '">' + e(k) + ': ' + n + '</span>').join(' ');
      const txMeta = [d.transaction.status, d.transaction.block != null ? 'Block ' + d.transaction.block : '',
        d.transaction.timestamp ? fmtTime(d.transaction.timestamp) : '',
        d.transaction.fee != null ? 'Fee ' + d.transaction.fee + ' ' + (d.transaction.fee_asset || '') : ''].filter(Boolean).join(' · ');
      const txSource = d.transaction.source_url
        ? '<a class="link" href="' + e(d.transaction.source_url) + '" target="_blank" rel="noopener">' + e(d.transaction.source || 'Transaction source') + '</a>'
        : e(d.transaction.source || 'Source unavailable');
      $('scTxResult').innerHTML = '<p>' + txLink(network, d.tx_hash) + ' · ' + d.addresses_screened +
        ' participants screened' + (d.addresses_truncated ? ' · <span class="badge b-warn">Participant cap reached</span>' : '') + '</p>' +
        '<p class="hint">' + e(txMeta) + ' · ' + txSource + '</p>' +
        '<p>' + (counts || 'No screening results') + '</p>' +
        (d.results.length ? table(['Address', 'Screening result', 'Reason'], d.results.map(r => [
          addrLink(network, r.address, r.address), '<span class="badge ' + cls(r.status) + '">' + e(r.status) + '</span>',
          e(r.reasons.join(' '))
        ])) : '') +
        (d.invalid_addresses.length ? '<p class="hint">Skipped invalid participant addresses: ' +
          e(d.invalid_addresses.map(x => x.address).join(', ')) + '</p>' : '') +
        '<p class="hint">' + e(d.note) + '</p>';
    } catch (err) { $('scTxResult').innerHTML = '<div class="message error">' + e(err.message) + '</div>'; }
    finally { button.disabled = false; button.textContent = 'Screen transaction'; }
  }

  async function go(ev) {
    ev.preventDefault();
    const addresses = $('scAddrs').value.split(/[\s,;]+/).map(x => x.trim()).filter(Boolean);
    const b = $('scGo'); b.disabled = true; b.textContent = 'Screening…';
    try {
      last = await api('/api/v1/intel/screen', {method: 'POST', body: JSON.stringify({network: $('scNet').value, addresses,
        check_exposure: $('scExposure').checked, include_indirect: $('scIndirect').checked})});
      render(last); $('scCsv').classList.remove('hidden');
    } catch (err) { $('scResult').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { b.disabled = false; b.textContent = 'Screen'; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('scForm').addEventListener('submit', go);
    $('scTxForm').addEventListener('submit', goTransaction);
    $('scTxCsv').addEventListener('click', transactionCsv);
    $('scCsv').addEventListener('click', () => last && csv());
    const onPage = () => {
      if ((location.hash || '').slice(1) === 'screen') {
        if (!$('scNet').options.length) fillNetworkSelect('scNet', false);
        if (!$('scTxNet').options.length) fillNetworkSelect('scTxNet', false);
      }
    };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length) { clearInterval(wait); onPage(); } }, 500);
  });
})();
