// AMLPro S3.18.01, S7.15.09: a wallet's relationships over time and its newest activity against its own past.
'use strict';
globalThis.walletTimeHtml = function (p) {
  const e = s => escapeHtml(s), v = p.time_view;
  if (!v) return '';
  if (!v.available) return `<p class="hint">Relationships over time: ${e(v.reason)}</p>`;
  const r = v.relationships, b = v.baseline, badge = {new: 'b-warn', ended: '', current: 'b-ok', 'single contact': ''};
  const change = c => `<li>${e(c.what)}${c.unit ? ' in ' + e(c.unit) : ''}: ${c.before != null ? e(c.before) + ' before, ' : ''}${e(c.now)} now${c.times ? ` (${e(c.times)} times ${e(c.direction)})` : ''}</li>`;
  return `<details class="mt"><summary>Relationships over time (${['new', 'current', 'ended', 'single contact'].filter(k => r.counts[k]).map(k => e(r.counts[k]) + ' ' + k).join(', ') || 'none'})</summary>` +
    `<p class="hint">New: first contact in the newest 30 days read. Ended: no contact in those 30 days. Read from ${e(fmtTime(v.from))} to ${e(fmtTime(v.to))}.${r.warning ? ' <b>' + e(r.warning) + '</b>' : ''}</p>` +
    table(['Address', 'Phase', 'First / last', 'In / Out', 'Started with', 'Longest pause'], r.items.map(x => [addrLink(p.network, x.address), `<span class="badge ${badge[x.phase] || ''}">${e(x.phase)}</span>`,
      e(fmtTime(x.first_at)) + '<br>' + e(fmtTime(x.last_at)), `${e(x.in_count)} / ${e(x.out_count)}`, e(x.started_with), x.longest_pause_days == null ? '—' : e(x.longest_pause_days) + (x.longest_pause_days === 1 ? ' day' : ' days')])) +
    (r.omitted ? `<p class="hint">${e(r.omitted)} more addresses are not shown.</p>` : '') + '</details>' +
    `<details class="mt"${b.available && b.changes.length ? ' open' : ''}><summary>Newest 30 days against this wallet's own past</summary>` +
    (b.available ? table(['', 'Before', 'Newest 30 days'], [['Transfers', e(b.before.transfers), e(b.now.transfers)], ['Transfers a day', e(b.before.per_day), e(b.now.per_day)],
      ['Different addresses', e(b.before.addresses), e(b.now.addresses)], ['Share sent', e(Math.round(b.before.sent_share * 100)) + '%', e(Math.round(b.now.sent_share * 100)) + '%'],
      ['Addresses not seen before', '—', b.now.new_address_share == null ? '—' : e(Math.round(b.now.new_address_share * 100)) + '%']]) +
      (b.changes.length ? `<p><b>Clear changes</b></p><ul>${b.changes.map(change).join('')}</ul>` : '<p class="hint">No figure changed three times or more.</p>') : `<p class="hint">Not enough history to compare. ${e(b.reason)}</p>`) +
    `<p class="hint">${v.complete_history ? '' : 'The past was only partly read. '}${e(v.note)}</p></details>`;
};
