// AMLPro S4.10: find a transaction from partial details (Transaction page).
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));

  function resultHtml(r) {
    const head = `<p class="hint">Searched ${e(r.searched)} transfers by: ${r.details_given.map(e).join(', ')}. ${e(r.exact)} match every detail.</p>`;
    if (!r.matches.length) return head + '<p class="hint">No transfer in the history read matches any of these details. Try reading more history or fewer details.</p>';
    return head + '<div class="tablewrap"><table><thead><tr><th>Match</th><th>Hash</th><th>Date</th><th>Direction</th><th>Amount</th><th>Other address</th><th>Did not match</th></tr></thead><tbody>' +
      r.matches.map(m => `<tr><td>${e(m.score)}</td><td class="mono"><button class="link" type="button" data-ts-open="${e(m.tx_hash)}">${e(m.tx_hash)}</button></td><td>${e(m.timestamp)}</td>` +
        `<td>${e(m.direction)}</td><td>${e(m.amount)} ${e(m.asset)}</td><td class="mono">${e(m.counterparty)}</td><td>${m.not_matched.map(e).join(', ') || '—'}</td></tr>`).join('') +
      `</tbody></table></div><p class="hint">${e(r.note)}</p>`;
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('tsForm')) return;
    el('tsForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const q = new URLSearchParams();
      for (const [k, id] of [['hash_part', 'tsHash'], ['counterparty_part', 'tsCp'], ['asset', 'tsAsset'], ['amount', 'tsAmount'], ['fee', 'tsFee'],
        ['direction', 'tsDir'], ['date_from', 'tsFrom'], ['date_to', 'tsTo']]) { const v = el(id).value.trim(); if (v) q.set(k, v); }
      if (q.get('date_to')) q.set('date_to', q.get('date_to') + 'T23:59:59Z');
      el('tsOut').innerHTML = '<p class="hint">Searching…</p>';
      try { el('tsOut').innerHTML = resultHtml(await api(`/api/v1/intel/tx-search/${encodeURIComponent(el('txNetwork').value)}/${encodeURIComponent(el('tsWallet').value.trim())}?${q}`)); }
      catch (err) { el('tsOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    });
    el('tsOut').addEventListener('click', ev => {
      const b = ev.target && ev.target.closest ? ev.target.closest('[data-ts-open]') : null;
      if (b && typeof investigateTx === 'function') investigateTx(el('txNetwork').value, b.dataset.tsOpen);
    });
  });
  globalThis.txSearchUx = {resultHtml};
})();
