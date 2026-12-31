// AMLPro: USD value of a transaction's transfers then (at the time they happened) or now (DefiLlama, free public prices).
// The two valuations are separate requests and separate views; their totals are never combined.
'use strict';
let usdRequest = 0;
async function loadTxUsd(network, hash) {
  const pick = document.getElementById('txUsdPick');
  let then = null;   // the historical answer does not change, so switching back needs no new request
  const show = async at => {
    const box = document.getElementById('txUsd');
    if (!box) return;
    const mine = ++usdRequest;
    const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
    const label = at === 'now' ? 'Value now' : 'Value then';
    box.innerHTML = `<p class="hint">Looking up ${label.toLowerCase()}…</p>`;
    try {
      const d = (at === 'then' && then) || await api(`/api/v1/intel/usd/tx/${encodeURIComponent(network)}/${encodeURIComponent(hash)}${at === 'now' ? '?at=now' : ''}`);
      if (mine !== usdRequest) return;
      if (at === 'then' && !d.error) then = d;
      box.innerHTML = usdHtml(d, at, label, esc) + (at === 'then' ? COMPARE_BUTTON : '');
      const button = box.querySelector && box.querySelector('[data-usd-compare]');
      if (button) button.onclick = () => compareOnchain(network, hash, box.querySelector('#txUsdCompare'), esc);
    } catch (err) {
      if (mine === usdRequest) box.innerHTML = `<p class="hint">${label}: not available (${esc(err.message)})</p>`;
    }
  };
  if (pick) {
    pick.querySelector('input[value="then"]').checked = true;
    pick.onchange = e => show(e.target.value === 'now' ? 'now' : 'then');
  }
  await show('then');
}

// S2.15.03: the coin's historical price beside a price that AMLPro reads itself from one Uniswap V3 pool on the chain.
const COMPARE_BUTTON = '<p><button type="button" class="btn secondary" data-usd-compare>Compare the coin price with an on-chain price</button></p><div id="txUsdCompare" aria-live="polite"></div>';

async function compareOnchain(network, hash, out, esc) {
  if (!out) return;
  out.innerHTML = '<p class="hint">Reading the on-chain price…</p>';
  try {
    out.innerHTML = compareHtml(await api(`/api/v1/intel/usd/compare/${encodeURIComponent(network)}/${encodeURIComponent(hash)}`), esc);
  } catch (err) {
    out.innerHTML = `<p class="hint">On-chain price: not available (${esc(err.message)})</p>`;
  }
}

function compareHtml(d, esc) {
  const none = 'not available';
  const dollars = v => v == null ? none : '$' + Number(v).toLocaleString(undefined, {maximumFractionDigits: 2});
  const when = t => t ? String(t).replace('T', ' ').replace('Z', ' UTC') : none;
  const c = d.onchain || {}, m = d.market || {};
  const ago = c.seconds_before_transaction == null ? '' : ` (${Math.round(c.seconds_before_transaction / 60)} min before the transaction)`;
  const rows = [
    [esc(d.sources.market.name), esc(dollars(m.price)), esc(when(m.price_time))],
    [esc(d.sources.onchain.name), esc(dollars(c.price)), esc(when(c.trade_time) + ago)]];
  return `<p><b>${esc(d.asset)} price then, two sources:</b> ` +
    (d.state === 'COMPARED' ? `the market-data price is <b>${esc(d.difference_percent)}%</b> from the on-chain price.` : esc(d.reason || 'not compared.')) + '</p>' +
    '<div class="tablewrap">' + table(['Source', 'Price (USD)', 'Price time'], rows) + '</div>' +
    (c.pool ? `<p class="hint">Pool <span class="mono">${esc(c.pool)}</span>, last trade in block ${esc(c.trade_block ?? none)}. ${esc(c.how_chosen || '')}</p>` : '') +
    ((c.assumptions || []).length ? `<p class="hint">Assumed: ${esc(c.assumptions.join(' '))}</p>` : '') +
    `<p class="hint">${esc((d.notes || []).join(' '))}</p>`;
}

function usdHtml(d, at, label, esc) {
  const none = 'not available';
  // Small prices and values must not be rounded to $0.
  const price = v => v == null ? none : '$' + Number(v).toLocaleString(undefined, Number(v) >= 1 ? {maximumFractionDigits: 2} : {maximumSignificantDigits: 4});
  const money = (v, nonZero) => v == null ? none : nonZero && Number(v) === 0 ? 'under $0.01' : price(v);
  const when = t => t ? String(t).replace('T', ' ').replace('Z', ' UTC') : none;
  const span = s => { const m = Math.floor(Math.abs(s) / 60); return m < 1 ? 'under 1 min' : m < 60 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min'; };
  const age = r => {
    if (r.usd_value == null) return none;
    if (at === 'now') return r.price_age_seconds == null ? none : span(r.price_age_seconds) + ' old' + (r.price_stale ? ' (stale)' : '');
    const s = r.price_time_delta_seconds;
    return s == null ? none : span(s) + (s < 0 ? ' before transfer' : s > 0 ? ' after transfer' : ' from transfer');
  };
  const conf = r => {
    const c = r.price_confidence;
    if (!c || !c.level) return '—';
    return c.level + (c.reasons && c.reasons.length ? ' (' + c.reasons.map(x => x.replace(/_/g, ' ')).join('; ') + ')' : '');
  };
  const priced = d.rows.filter(r => r.usd_value != null);
  const times = priced.map(r => r.price_time).filter(Boolean).sort();
  const dates = !times.length ? none : times[0] === times[times.length - 1] ? when(times[0]) : `${when(times[0])} to ${when(times[times.length - 1])}`;
  const stale = priced.filter(r => r.price_stale).length;
  const head = ['Asset', 'Amount', at === 'now' ? 'Price now' : 'Price then', label + ' (USD)', 'Price time', 'Price age', 'Source'];
  if (at === 'then') head.push('Price confidence');
  const pc = d.price_confidence;
  return `<p><b>${label}: ${esc(money(d.total_usd, priced.some(r => Number(r.amount) !== 0)))}</b> <span class="hint">(${esc(d.priced)} of ${d.rows.length} transfers priced${d.total_is_partial ? '; partial total' : ''}). Price time: ${esc(dates)}. Source: ${esc(d.source.name)}.</span></p>` +
    (stale ? `<p class="hint"><b>Stale price:</b> ${stale} of the prices used here ${stale === 1 ? 'is' : 'are'} more than 1 hour old.</p>` : '') +
    (d.rows.length ? '<div class="tablewrap">' + table(head, d.rows.map(r => {
      const has = r.usd_value != null;
      const cells = [esc(r.asset), esc(r.amount), esc(price(has ? r.usd_price : null)), esc(money(r.usd_value, Number(r.amount) !== 0)),
        esc(has ? when(r.price_time) : none), esc(age(r)), esc(has ? d.source.name : none)];
      if (at === 'then') cells.push(esc(conf(r)));
      return cells;
    })) + '</div>' : '') +
    (pc && pc.lowest ? `<p class="hint">Lowest price confidence: <b>${esc(pc.lowest)}</b> (high ${esc(pc.high)}, medium ${esc(pc.medium)}, low ${esc(pc.low)}). ${esc(pc.method)}</p>` : '') +
    (d.not_priced.length ? `<p class="hint">Not priced: ${esc(d.not_priced.join(', '))}.</p>` : '') +
    (d.error ? `<p class="hint">${esc(d.error)}</p>` : '') +
    `<p class="hint">${esc(d.note)} Source: <a href="${esc(d.source.website || d.source.url)}" target="_blank" rel="noopener noreferrer">${esc(d.source.name)}</a>.</p>`;
}
globalThis.loadTxUsd = loadTxUsd;
globalThis.compareHtml = compareHtml;
