// AMLPro: price and supply of issuer-listed stablecoins (S5.11.02). Unknown is shown as unknown, never as normal.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  // The price source is named and linked wherever a price is shown (credit promised to DefiLlama, 2027-01-01).
  const priceSource = s => s && typeof s === 'object' ? (/^https:\/\//i.test(String(s.website || s.url || '')) ? `<a href="${e(s.website || s.url)}" target="_blank" rel="noopener noreferrer">${e(s.name)}</a>` : e(s.name)) : e(s || 'unknown');
  const STATE = {serious: ['b-bad', 'Serious'], watch: ['b-warn', 'Watch'], normal: ['b-ok', 'Normal'], unknown: ['', 'Unknown']};
  const check = c => { const [cls, name] = STATE[c && c.state] || STATE.unknown; return `<span class="badge ${cls}">${name}</span><br>${e(c && c.text)}`; };
  const amount = v => v == null ? 'unknown' : Number(v).toLocaleString(undefined, {maximumFractionDigits: 0});

  function html(d) {
    const s = d.summary || {}, found = (s.serious || 0) + (s.watch || 0);
    const head = found ? `${found} finding(s) to look at.` : s.unknown ? 'Nothing unusual in what could be read, but some values are unknown.' : 'Price and supply are inside the expected range.';
    return `<div class="message${s.serious ? ' error' : ''}"><strong>${e(head)}</strong></div><div class="tablewrap">` +
      table(['Coin', 'Network', 'Price', 'Supply', 'Supply change'], (d.rows || []).map(r => [e(r.symbol), e(typeof netName === 'function' ? netName(r.network) : r.network),
        check(r.price_check), e(amount(r.supply)), check(r.supply_check)])) +
      `</div><p class="hint">Read ${e(fmtTime(d.taken_at))}. ${e(d.rule)} ${e(d.note)} Price source: ${priceSource(d.price_source)}.</p>`;
  }

  async function load() {
    const out = $('scOut'), button = $('scLoad');
    button.disabled = true; out.innerHTML = '<p class="hint">Reading the contracts and prices…</p>';
    try { out.innerHTML = html(await api('/api/v1/intel/stablecoins')); }
    catch (err) { out.innerHTML = `<div class="message error">The check did not finish, so price and supply are unknown. ${e(err.message)}</div>`; }
    finally { button.disabled = false; }
  }
  globalThis.stablecoinCheck = {html};
  document.addEventListener('DOMContentLoaded', () => $('scLoad').addEventListener('click', load));
})();
