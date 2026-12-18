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
    const conf = r => {
      const c = r.price_confidence;
      if (!c || !c.level) return '—';
      return c.level + (c.reasons && c.reasons.length ? ' (' + c.reasons.map(x => x.replace(/_/g, ' ')).join('; ') + ')' : '');
    };
    const pc = d.price_confidence;
    box.innerHTML = (d.total_usd != null ? `<p><b>Value at the time: ${esc(fmt(d.total_usd))}</b> <span class="hint">(${d.priced} of ${d.rows.length} transfers priced)</span></p>` : '') +
      (rows.length ? '<div class="tablewrap">' + table(['Asset', 'Amount', 'Price then', 'USD value', 'Price time', 'Price confidence'], rows.map(r =>
        [esc(r.asset), esc(r.amount), esc(fmt(r.usd_price)), esc(fmt(r.usd_value)), esc(r.price_time || '—'), esc(conf(r))])) + '</div>' : '') +
      (pc && pc.lowest ? `<p class="hint">Lowest price confidence: <b>${esc(pc.lowest)}</b> (high ${esc(pc.high)}, medium ${esc(pc.medium)}, low ${esc(pc.low)}). ${esc(pc.method)}</p>` : '') +
      (d.not_priced.length ? `<p class="hint">Not priced: ${esc(d.not_priced.join(', '))}.</p>` : '') +
      (d.error ? `<p class="hint">${esc(d.error)}</p>` : '') +
      `<p class="hint">${esc(d.note)} Source: <a href="${esc(d.source.url)}" target="_blank" rel="noopener noreferrer">${esc(d.source.name)}</a>.</p>`;
  } catch (err) {
    if (mine === usdRequest) box.innerHTML = `<p class="hint">USD value unavailable: ${esc(err.message)}</p>`;
  }
}
globalThis.loadTxUsd = loadTxUsd;
