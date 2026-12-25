// AMLPro S7.18.03: TRON wallets beside wallets that Tether froze later. A lead with its measured error rates; never part of the score.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const link = a => typeof addrLink === 'function' ? addrLink('tron', a) : e(a), num = v => Number(v).toLocaleString('en-US', {maximumFractionDigits: 2});
  const table = (heads, rows) => `<div class="tablewrap"><table><thead><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const signals = (title, rows) => rows.length ? `<h4>${title}</h4>` + table(['Signal', 'Seen', 'Points'], rows.map(r => [e(r.signal), r.seen ? 'yes' : 'no', e((r.points > 0 ? '+' : '') + r.points)])) : '';

  // How often the mark was right and wrong, in whole wallets, with the range that 80 wallets can support.
  function measuredHtml(m, on) {
    const row = (name, r) => [e(name), `${e(r.frozen_marked)} of ${e(r.frozen)} (${e(r.frozen_percent)}%, range ${e(r.frozen_interval.join(' to '))}%)`,
      `${e(r.ordinary_marked)} of ${e(r.ordinary)} (${e(r.ordinary_percent)}%, range ${e(r.ordinary_interval.join(' to '))}%)`];
    return '<h4>How well this worked when it was measured</h4>' + table(['Wallets', 'Frozen later and marked', 'Ordinary, but marked by mistake'],
      [row('Not used for the model', m.final_half), row('One year older', m.one_year_older)]) + `<p class="hint">Measured on ${e(on)}. Nobody checked who the ordinary wallets are.</p>`;
  }

  function html(d) {
    const own = d.own_freeze, badge = {marked: ['b-warn', 'Looks alike'], not_marked: ['', 'Below the limit'], not_comparable: ['', 'Cannot be compared'], already_frozen: ['b-bad', 'Frozen']}[d.state] || ['', d.state];
    let out = `<p><span class="badge ${badge[0]}">${e(badge[1])}</span> ${e(d.text)}</p>`;
    if (own) out += `<p>Frozen on ${e(own.frozen)} (${typeof txLink === 'function' ? txLink('tron', own.frozen_tx) : e(own.frozen_tx)})${own.released ? `, released on ${e(own.released)}` : ''}${own.destroyed ? `, balance destroyed on ${e(own.destroyed)}` : ''}.</p>`;
    if (d.frozen_counterparty_count !== undefined) {
      out += `<h4>Payments with wallets that Tether froze</h4>` + (d.frozen_counterparty_count ? table(['Wallet', 'Frozen on', 'Received from it', 'Sent to it', 'Last payment'],
        d.frozen_counterparties.map(c => [link(c.address), e(c.frozen) + (c.released ? `<br><small class="hint">released ${e(c.released)}</small>` : ''), e(num(c.received_from)) + ' USDT', e(num(c.sent_to)) + ' USDT', e(c.last_payment)])) +
        (d.frozen_counterparty_count > d.frozen_counterparties.length ? `<p class="hint">${e(d.frozen_counterparty_count)} in all; the largest are shown.</p>` : '') +
        '<p class="hint">Compare the two dates: a payment before the freeze is not the same as one after it.</p>' : `<p class="hint">None in the ${e(d.payments_read)} USDT payments that were read.</p>`) +
        (d.all_payments_read ? '' : '<p class="hint">Only the newest payments were read; older ones are unknown.</p>');
    }
    if (d.points !== undefined) out += `<p class="mt"><b>${e(d.points)} points</b>, limit ${e(d.limit)}</p>` + signals('What speaks for it', d.for) + signals('What speaks against it', d.against) +
      (d.small_signals ? `<p class="hint">${e(d.small_signals)} more signals change the points by less than 0.1 each.</p>` : '');
    if (d.state !== 'already_frozen') out += measuredHtml(d.measured, d.measured_on);
    return out + `<p class="hint">${e(d.note)} Source: ${e(d.source)}.</p>`;
  }

  function show(network, address) {
    const box = document.getElementById('wFreezeLike');
    if (!box) return;
    if (network !== 'tron') { box.innerHTML = ''; return; }
    box.innerHTML = '<h3>Beside wallets that Tether froze</h3><p class="hint">Reads the newest 100 payments and compares them with wallets that Tether froze later. A lead only.</p>' +
      '<button class="btn secondary" type="button">Compare now</button><div class="mt" role="status" aria-live="polite"></div>';
    const button = box.querySelector('button'), out = box.querySelector('[role=status]');
    button.addEventListener('click', async () => {
      button.disabled = true; out.innerHTML = '<p class="hint">Reading the payments…</p>';
      try { const d = await api('/api/v1/intel/freeze-similarity/tron/' + encodeURIComponent(address)); if (document.body.contains(out)) out.innerHTML = html(d); }
      catch (err) { out.innerHTML = `<div class="message error">Not compared, so nothing is known: ${e(err.message || err)}</div>`; }
      finally { button.disabled = false; }
    });
  }
  const NETWORK = {tron: 'TRON', ethereum: 'Ethereum'};
  function statusHtml(d) {
    return table(['Coin', 'Network', 'Frozen', 'Released again', 'Balance destroyed', 'Since', 'Newest event', 'List last read'], d.sources.map(s => [e(s.token) + ' <small class="hint">' + e(s.issuer) + '</small>', e(NETWORK[s.network] || s.network),
      s.frozen || s.last_read ? e(num(s.frozen)) : 'not read yet', e(num(s.released)), e(num(s.destroyed)), e(s.since || '—'), e(s.newest_event || '—'),
      (s.last_read ? e(typeof fmtTime === 'function' ? fmtTime(s.last_read) : s.last_read) : s.frozen ? 'copy that came with the app' : 'never') + (s.last_error ? `<br><small class="hint">Last try failed: ${e(s.last_error)}</small>` : '')])) + `<p class="hint">${e(d.note)}</p>`;
  }
  async function status() {
    const out = document.getElementById('ifOut');
    if (!out || location.hash !== '#sanctions') return;
    try { out.innerHTML = statusHtml(await api('/api/v1/intel/issuer-freezes/status')); }
    catch (err) { out.innerHTML = `<div class="message error">The state of these lists is unknown: ${e(err.message || err)}</div>`; }
  }
  if (typeof window !== 'undefined' && window.addEventListener) { window.addEventListener('hashchange', status); window.addEventListener('amlpro:networks-ready', status); }
  globalThis.freezeSimilarity = {html, show, statusHtml};
})();
