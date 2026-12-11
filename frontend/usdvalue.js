// AMLPro: USD value of a transaction's transfers at the time they happened (DefiLlama, free public prices).
'use strict';
let usdRequest = 0;
async function loadTxUsd(network, hash) {
  const box = document.getElementById('txUsd');
  if (!box) return;
  const mine = ++usdRequest;
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  box.innerHTML = '<p class="hint">Looking up USD value at the transaction time…</p>';
  try {
    const d = await api(`/api/v1/intel/usd/tx/${encodeURIComponent(network)}/${encodeURIComponent(hash)}`);
    if (mine !== usdRequest) return;
    const fmt = v => v == null ? '—' : '$' + Number(v).toLocaleString(undefined, {maximumFractionDigits: 2});
    const rows = d.rows.filter(r => r.usd_value != null);
    box.innerHTML = (d.total_usd != null ? `<p><b>Value at the time: ${esc(fmt(d.total_usd))}</b> <span class="hint">(${d.priced} of ${d.rows.length} transfers priced)</span></p>` : '') +
      (rows.length ? '<div class="tablewrap">' + table(['Asset', 'Amount', 'Price then', 'USD value', 'Price time'], rows.map(r =>
        [esc(r.asset), esc(r.amount), esc(fmt(r.usd_price)), esc(fmt(r.usd_value)), esc(r.price_time || '—')])) + '</div>' : '') +
      (d.not_priced.length ? `<p class="hint">Not priced: ${esc(d.not_priced.join(', '))}.</p>` : '') +
      (d.error ? `<p class="hint">${esc(d.error)}</p>` : '') +
      `<p class="hint">${esc(d.note)} Source: <a href="${esc(d.source.url)}" target="_blank" rel="noopener noreferrer">${esc(d.source.name)}</a>.</p>`;
  } catch (err) {
    if (mine === usdRequest) box.innerHTML = `<p class="hint">USD value unavailable: ${esc(err.message)}</p>`;
  }
}
globalThis.loadTxUsd = loadTxUsd;
