// AMLPro S5.12.02, S5.12.08: treasury flows and the reconciliation report, beside the DAO governance card on the Explorer utilities page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  // The price source is named and linked wherever a price is shown (credit promised to DefiLlama, 2027-01-01).
  const priceSource = s => s && typeof s === 'object' ? (/^https:\/\//i.test(String(s.website || s.url || '')) ? `<a href="${e(s.website || s.url)}" target="_blank" rel="noopener noreferrer">${e(s.name)}</a>` : e(s.name)) : e(s || 'unknown');
  const base = (net, address) => `/api/v1/intel/defi/${encodeURIComponent(net)}/treasury/${encodeURIComponent(address)}`;
  const row = (label, html) => `<div style="overflow-wrap:anywhere"><span class="hint">${e(label)}:</span> ${html}</div>`;
  const who = (net, a) => a ? addrLink(net, a, a) : 'not given';
  const list = xs => xs.length ? '<ul>' + xs.map(x => `<li style="overflow-wrap:anywhere">${x}</li>`).join('') + '</ul>' : '';
  const fold = (title, html) => `<details><summary style="min-height:24px">${e(title)}</summary>${html}</details>`;
  const box = html => `<div class="message" style="overflow-wrap:anywhere">${html}</div>`;
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  const usd = v => v == null ? 'no price' : 'about $' + Number(v).toLocaleString('en-US', {maximumFractionDigits: 0}) + ' today';
  const contract = (net, a) => a ? ` <small class="hint">token contract</small> ${who(net, a)}` : '';
  let seq = 0, shown = null;

  function periodHtml(d) {
    const p = d.period, part = (name, x) => row(name, !x ? 'not read, or not known how far back' : x.whole ? 'read from the start of the chain' : `read after block ${e(x.after_block)}${x.after_time ? ' (' + e(fmtTime(x.after_time)) + ')' : ''}`);
    return part('Coin transfers', p.coin) + part('Token transfers', p.tokens) + row('Up to', p.last_block == null ? e(fmtTime(p.read_at)) : `block ${e(p.last_block)}${p.last_time ? ' (' + e(fmtTime(p.last_time)) + ')' : ''}`) +
      (d.not_read.length ? '<b>Not read or uncertain</b>' + list(d.not_read.map(e)) : '');
  }

  function leftHtml(left) {
    const rows = Object.entries(left);
    return rows.length ? `<p class="hint">Left out: ${e(rows.map(([k, n]) => `${n} ${k}`).join('; '))}.</p>` : '';
  }

  function assetHtml(d, a) {
    return `<li style="border-top:1px solid var(--line);padding:8px 0;overflow-wrap:anywhere"><b>${e(a.asset)}</b>${contract(d.network, a.contract)}` +
      row('In', `${e(a.incoming)} (${e(a.in_count)})`) + row('Out', `${e(a.outgoing)} (${e(a.out_count)})`) + row('Held now', a.held_now == null ? 'none, or not read' : `${e(a.held_now)}, ${e(usd(a.held_usd))}`) +
      (a.without_amount ? `<p class="hint">${e(plural(a.without_amount, 'transfer'))} without a readable amount, not in the sums.</p>` : '') +
      (a.months.length ? fold('By month', '<div class="tablewrap"><table><thead><tr><th>Month</th><th>In</th><th>Out</th></tr></thead><tbody>' +
        a.months.map(m => `<tr><td>${e(m.month)}</td><td>${e(m.incoming)}</td><td>${e(m.outgoing)}</td></tr>`).join('') + '</tbody></table></div>') : '') + '</li>';
  }
  const assetsHtml = (d, xs) => `<ul style="list-style:none;margin:0;padding:0">${xs.map(a => assetHtml(d, a)).join('')}</ul>`;

  const KINDS = {proposal: 'proposal', operation: 'timelock operation', safe: 'Safe transaction', safe_module: 'Safe module (no owner signatures needed)'};
  function signersHtml(d, s) {
    if (s.kind !== 'safe') return '';
    if (!s.confirmations) return ' (nonce and signers not known)';
    return `, nonce ${s.nonce == null ? 'not known' : e(s.nonce)}` + fold(`${plural(s.confirmations.length, 'confirmation')}${s.required == null ? '' : ', ' + s.required + ' needed'}`,
      list(s.confirmations.map(c => `${who(d.network, c.owner)}${c.at ? ' ' + e(fmtTime(c.at)) : ''}`)));
  }

  function linkHtml(d, link) {
    if (link.status === 'none') return 'no proposal found in what was read, and no timelock operation or Safe transaction';
    if (link.status === 'not_checked') return 'not checked: ' + e(link.reason);
    return (link.status === 'linked' ? '' : 'another contract in the same transaction; AMLPro could not confirm that it belongs to this treasury. ') + link.steps.map(s =>
      `${KINDS[s.kind] || 'step'} ${s.kind === 'safe_module' ? who(d.network, s.id) : `<span class="mono">${e(s.id)}</span>`} of ${s.contract === d.address ? 'this treasury' : who(d.network, s.contract)}${s.confirmed ? '' : ' (unconfirmed contract)'}${signersHtml(d, s)}`).join('; ');
  }

  function recipientHtml(d, r) {
    const f = r.facts, labels = ((f || {}).labels || []).map(l => `${l.label} (${l.classification}, ${l.source})`).join('; ');
    return `${who(d.network, r.address)}${r.burn ? ' <span class="badge">burn address</span>' : ''}${r.copy ? ' <span class="badge b-warn">looks like a copy of another address here</span>' : ''}` +
      row('Paid', e(r.assets.map(a => `${a.amount} ${a.asset}`).join(', '))) + row('Payments', `${e(r.payments)}, ${e(usd(r.usd_now))}${r.usd_part ? ' for the part with a price' : ''}`) +
      row('Labels', labels ? e(labels) : f ? 'none in AMLPro' : 'not checked') + row('Sanctions list', d.sanctions_checked && f ? e(f.sanctions) : 'not checked') +
      (((f || {}).warning || []).length ? `<div><span class="badge b-warn">Check</span> ${e(f.warning.join('; '))}</div>` : '');
  }

  function flowsHtml(d) {
    const main = d.assets.filter(a => !a.received_only), quiet = d.assets.filter(a => a.received_only), n = d.links;
    const count = (key, text) => n[key] ? [`${e(n[key])} ${text}`] : [];
    const by = Object.entries(d.carried_by || {}).map(([k, x]) => `${e(KINDS[k] || k)}: ${e(x)}`).join(', ').replace(/^(.+)$/, ' ($1)');
    return periodHtml(d) + `<h3>In and out per asset</h3>` + (main.length ? assetsHtml(d, main) : '<p class="hint">No transfers in what was read.</p>') +
      (quiet.length ? fold(`${plural(quiet.length, 'token')} only received, without a market price (often unwanted airdrops)`, assetsHtml(d, quiet)) : '') +
      (d.assets_omitted ? `<p class="hint">${e(d.assets_omitted)} more assets are not shown.</p>` : '') +
      (d.spam_total ? fold(`${plural(d.spam_total, 'token')} left out as possible spam or fake`, list(d.spam.map(s => `${e(s.asset)}: in ${e(s.incoming)}, out ${e(s.outgoing)}. ${e(s.reason)}${contract(d.network, s.contract)}`))) : '') + leftHtml(d.left_out) +
      `<h3>Largest recipients</h3>` + (d.recipients.length ? `<p class="hint">${e(d.recipients.length)} of ${e(d.recipients_total)}, by today's value.</p><ul style="padding-left:18px">${d.recipients.map(r => `<li style="padding:6px 0">${recipientHtml(d, r)}</li>`).join('')}</ul>` : '<p class="hint">No payments out in what was read.</p>') +
      `<h3>Payments out and what carried them</h3>` + list([...count('linked', 'carried by a proposal, timelock operation or Safe transaction of this treasury' + by), ...count('same_transaction', 'with an event of another or unconfirmed contract'),
        ...count('none', 'with no proposal found in what was read'), ...count('not_checked', 'not checked')]) +
      (d.payments.length ? fold(`Show ${d.payments.length === d.payments_total ? 'all' : 'the newest ' + d.payments.length + ' of ' + d.payments_total} payments`, '<ul style="padding-left:18px">' + d.payments.map(p =>
        `<li style="padding:6px 0;overflow-wrap:anywhere"><b>${p.amount == null ? 'Unknown amount' : e(p.amount)} ${e(p.asset)}</b> to ${who(d.network, p.to_address)}${row('When', p.timestamp ? e(fmtTime(p.timestamp)) : 'unknown')}${row('Carried by', linkHtml(d, p.link))}` +
        `<button type="button" class="link mono" style="min-height:24px" data-tx="${e(p.tx_hash)}" data-net="${e(d.network)}">${e(p.tx_hash)}</button></li>`).join('') + '</ul>') : '') +
      `<h3>Held now</h3>` + (d.holdings.error ? `<p class="hint">Not read: ${e(d.holdings.error)}</p>` : list(d.holdings.assets.filter(a => a.usd_value != null).map(a => `${e(a.amount)} ${e(a.asset)}, ${e(usd(a.usd_value))}`)) +
        row('Total of the assets with a price', e(usd(d.holdings.total_usd))) + (d.holdings.note ? `<p class="hint">${e(d.holdings.note)}</p>` : '')) +
      d.notes.map(x => `<p class="hint">${e(x)}</p>`).join('') + `<p class="hint">Source: ${e(d.source)}; prices: ${priceSource(d.prices.source)} · ${e(fmtTime(d.retrieved_at))}</p>`;
  }

  const STATES = {AGREES: ['Adds up', ''], DIFFERENT: ['Differs', 'b-warn'], NOT_CHECKABLE: ['Not checkable', '']};
  function checkedHtml(d, a) {
    const [text, tone] = STATES[a.state] || ['Unknown', 'b-warn'], v = x => x == null ? 'not known' : e(x);
    return `<li style="border-top:1px solid var(--line);padding:8px 0;overflow-wrap:anywhere"><b>${e(a.asset)}</b> <span class="badge ${tone}">${e(text)}</span>${contract(d.network, a.contract)}` +
      (a.reason ? `<div>${a.state === 'DIFFERENT' ? 'Difference' : 'Why'}: ${e(a.reason)}.</div>` : '') +
      row(`Opening balance${a.from_block == null ? '' : ' before block ' + a.from_block}`, v(a.opening)) + row('In', `${v(a.incoming)} (${e(a.in_count)})`) + row('Out', `${v(a.outgoing)} (${e(a.out_count)})`) + row('Network fees', v(a.fees)) +
      row('Expected closing balance', v(a.expected)) + row(`Balance on the chain at block ${a.to_block}`, v(a.closing)) +
      (a.rows_outside ? `<p class="hint">${e(plural(a.rows_outside, 'transfer'))} outside these blocks not used.</p>` : '') + '</li>';
  }

  function reportHtml(d) {
    return `<p><b>${e(d.statement)}</b></p>` + periodHtml(d) + `<ul style="list-style:none;margin:8px 0;padding:0">${d.assets.map(a => checkedHtml(d, a)).join('')}</ul>` +
      (d.assets_not_checked.length ? fold('Tokens that were not checked', list(d.assets_not_checked.map(a => `${e(a.asset)}, ${e(plural(a.rows, 'transfer'))}${contract(d.network, a.contract)}`))) : '') + leftHtml(d.left_out) +
      d.limitations.map(x => `<p class="hint">${e(x)}</p>`).join('') + `<p class="hint">History: ${e(d.sources.history)}. Balances: ${e(d.sources.balances)}. ${e(fmtTime(d.generated_at))}</p>` +
      `<div class="formrow"><button class="btn secondary" type="button" data-treasury-file="csv">Download CSV</button><button class="btn secondary" type="button" data-treasury-file="json">Download JSON</button></div>` +
      `<p class="hint">A file is a new read with all ${e(d.entries)} or more rows behind the sums, so its last block is later than here. It counts as one search and is recorded in the audit log.</p><div id="treasuryFile" role="status" aria-live="polite"></div>`;
  }

  async function run(kind) {
    const net = $('treasuryNet').value, address = $('treasuryAddress').value.trim(), out = $('treasuryOut'), mine = ++seq, buttons = document.querySelectorAll('#treasuryForm button');
    if (!/^0x[0-9a-fA-F]{40}$/.test(address)) { out.innerHTML = '<div class="message error">Enter an address: 0x followed by 40 hexadecimal characters.</div>'; return; }
    buttons.forEach(b => { b.disabled = true; });
    out.innerHTML = '<div class="message">Reading the history. This can take one to two minutes…</div>';
    try {
      const d = await api(base(net, address) + (kind === 'check' ? '/reconciliation' : ''));
      if (mine === seq) { shown = d; out.innerHTML = box(kind === 'check' ? reportHtml(d) : flowsHtml(d)); }
    } catch (err) { if (mine === seq) out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    finally { if (mine === seq) buttons.forEach(b => { b.disabled = false; }); }
  }

  async function file(button) {
    const d = shown, format = button.dataset.treasuryFile, say = $('treasuryFile');
    button.disabled = true; say.textContent = 'Making the file. This can take one to two minutes…';
    try { await downloadGet(`${base(d.network, d.address)}/reconciliation/export?format=${format}`, `amlpro-treasury-${d.network}-${d.address.slice(0, 10)}.${format}`); say.textContent = 'File downloaded.'; }
    catch (err) { say.textContent = 'No file was made. ' + err.message; }
    finally { button.disabled = false; }
  }

  function fillNetworks() {
    if (!$('treasuryNet') || typeof NETS === 'undefined') return;
    $('treasuryNet').innerHTML = NETS.filter(n => n.family === 'EVM').map(n => `<option value="${e(n.id)}">${e(n.name)}</option>`).join('');
  }

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="utilities"]');
    if (!page || document.getElementById('treasuryCard')) return;
    page.insertAdjacentHTML('beforeend', '<div class="card mt" id="treasuryCard"><div class="sectionhead"><div><h2>DAO treasury</h2><small>What came in and went out, who was paid, which proposal or Safe transaction carried it, and whether it adds up to the balance</small></div><span class="badge">READ ONLY</span></div>' +
      '<form id="treasuryForm" class="formrow"><select class="field" id="treasuryNet" aria-label="Network"></select><input class="field" id="treasuryAddress" aria-label="Treasury address" placeholder="Timelock, Safe or treasury address (0x…)" style="flex:1 1 300px;min-width:0" maxlength="42" required>' +
      '<button class="btn" type="submit">Read flows</button><button class="btn secondary" type="button" id="treasuryCheck">Check against balances</button></form><div id="treasuryOut" class="mt" role="status" aria-live="polite"></div></div>');
    fillNetworks();
    window.addEventListener('amlpro:networks-ready', fillNetworks);
    $('treasuryForm').addEventListener('submit', event => { event.preventDefault(); run('flows'); });
    $('treasuryCheck').addEventListener('click', () => run('check'));
    $('treasuryOut').addEventListener('click', event => { const b = event.target.closest('[data-treasury-file]'); if (b) file(b); });
    page.addEventListener('click', event => {  // from the Governor card
      const b = event.target.closest('[data-treasury]');
      if (!b) return;
      $('treasuryNet').value = b.dataset.net; $('treasuryAddress').value = b.dataset.treasury;
      $('treasuryCard').scrollIntoView({block: 'start'}); run('flows');
    });
  });
  globalThis.treasuryUi = {flowsHtml, reportHtml};
})();
