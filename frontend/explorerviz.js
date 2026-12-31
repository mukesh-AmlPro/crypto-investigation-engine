// AMLPro Explorer wallet dashboard (S12.21.02, design reference docs/design/references/04-explorer.jpg).
// Adds a profile strip, activity chart, asset mix, earliest funding, counterparty map and an hour-by-weekday heatmap
// above the existing wallet intelligence panels. Everything comes from the wallet profile already retrieved by
// intel.js (GET /api/v1/intel/wallet/...): the transfer sample, counterparties, risk, sanctions and coverage.
// Figures describe the retrieved sample unless the source reports complete history; no value is estimated.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const PAL = ['#e3b25b', '#7aa7ff', '#4cc38a', '#f6a36a', '#b18cff', '#6b6f78'];
  const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const n = v => { const x = parseFloat(v); return isFinite(x) ? x : 0; };
  const fmtN = v => { const a = Math.abs(v); return a >= 1e6 ? (v / 1e6).toFixed(2) + 'M' : a >= 1 ? v.toLocaleString(undefined, {maximumFractionDigits: 4}) : String(+v.toPrecision(4)); };
  const sampleWord = p => ((p.coverage || {}).complete_history ? 'full history' : 'retrieved sample');

  const tokenId = t => String(t.token_id ?? '').trim();
  const nameOf = t => String(t.asset || '') + (t.contract ? ' (' + t.contract + ')' : '') + (tokenId(t) ? ' #' + tokenId(t) : '');
  const keyOf = t => {
    const contract = String(t.contract || '').trim();
    return JSON.stringify([t.asset, /^0x[a-f\d]{40}$/i.test(contract) ? contract.toLowerCase() : contract, tokenId(t)]);
  };
  const excluded = new Set(['failed', 'failure', 'error', 'pending', 'reverted', 'dropped', 'canceled', 'cancelled', 'rejected']);
  const noise = new Set(['zero_value', 'lookalike_token', 'dust_token', 'advert_token']);

  // Rank decimal strings by position of the leading digit, then significant digits.
  // Converting to a JS number first can make two distinct amounts equal.
  function magnitude(value) {
    const parts = /^\+?(\d+)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(String(value ?? '').trim());
    if (!parts) return null;
    const digits = parts[1] + (parts[2] || ''), first = digits.search(/[1-9]/);
    const order = parts[1].length - first - 1 + Number(parts[3] || 0);
    if (first < 0 || Math.abs(order) > 120) return null;
    return {order, digits: digits.slice(first).replace(/0+$/, '')};
  }
  function payment(t) {
    if (!['in', 'out'].includes(t.direction) || !t.asset || !t.tx_hash || !Number.isFinite(Date.parse(t.timestamp))) return false;
    if (excluded.has(String(t.status || '').trim().toLowerCase()) || (Array.isArray(t.flags) && t.flags.some(f => noise.has(f)))) return false;
    if (!t.contract && (tokenId(t) || ['nft', 'multi_token', 'token'].includes(t.kind))) return false;
    if (!tokenId(t) && ['nft', 'multi_token'].includes(t.kind)) return false;
    return !!magnitude(t.amount);
  }
  function larger(a, b) {
    const left = magnitude(a.amount), right = magnitude(b.amount);
    return left.order > right.order || (left.order === right.order && left.digits > right.digits) ? a : b;
  }
  const chronologically = (a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp);

  // Received and sent of the network's own coin; amounts in different assets are never added together.
  function received(p) {
    const v = (p.volumes || []).find(x => !x.contract && !tokenId(x) && x.asset === (p.balance || {}).asset);
    return v && v.incoming != null ? [[`Received / sent (${sampleWord(p)})`, `${e(fmtN(n(v.incoming)))} / ${e(fmtN(n(v.outgoing)))} ${e(v.asset)}`]] : [];
  }

  // Fixed points of the sample in time order. The largest transfer is the largest of the asset that moves most often.
  function milestones(p, rows) {
    const dated = rows.filter(payment).sort(chronologically);
    if (dated.length < 2) return '';
    const groups = new Map(), days = new Map();
    for (const t of dated) {
      const key = keyOf(t), day = new Date(t.timestamp).toISOString().slice(0, 10);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(t);
      days.set(day, (days.get(day) || 0) + 1);
    }
    const common = [...groups.values()].sort((a, b) => b.length - a.length)[0];
    const big = common.reduce(larger), busy = [...days].sort((a, b) => b[1] - a[1])[0];
    const at = [[dated[0].timestamp, 'First transfer', txLink(p.network, dated[0].tx_hash)], [big.timestamp, `Largest ${e(nameOf(big))} transfer: ${e(big.amount)}`, txLink(p.network, big.tx_hash)],
      ...(busy[1] > 1 ? [[busy[0], `Busiest day: ${e(busy[1])} transfers`, '']] : []), [dated.at(-1).timestamp, 'Latest transfer', txLink(p.network, dated.at(-1).tx_hash)]];
    return `<h4 class="mt" style="margin-bottom:10px">Wallet timeline</h4><div class="ds-timeline" style="overflow-wrap:anywhere">${at.sort((a, b) => Date.parse(a[0]) - Date.parse(b[0])).map(([t, what, link]) => `<div><time>${e(new Date(t).toISOString().slice(0, 10))}</time><br><b>${what}</b> ${link}</div>`).join('')}</div>`;
  }

  function strip(p) {
    const bal = p.balance || {}, r = p.risk || {}, s = p.sanctions || {}, ex = p.exposure || {};
    const flags = [];
    if (/Confirmed|Potential/.test(s.classification || '')) flags.push(['b-Critical', s.classification]);
    if ((ex.direct_sanctioned || []).length) flags.push(['b-Critical', `${ex.direct_sanctioned.length} sanctioned counterpart${ex.direct_sanctioned.length > 1 ? 'ies' : 'y'}`]);
    if ((ex.direct_high_risk || []).length) flags.push(['b-High', `${ex.direct_high_risk.length} high-risk counterpart${ex.direct_high_risk.length > 1 ? 'ies' : 'y'}`]);
    for (const l of (p.labels || []).slice(0, 2)) flags.push(['', l.label || l.category]);
    const cells = [['Network', e(p.network_name)], ['Balance', e(bal.error ? 'Unavailable' : `${bal.balance ?? '—'} ${bal.asset || ''}`)],
      ['Transactions', e(`${(p.transaction_count_in_sample || 0).toLocaleString()} (${sampleWord(p)})`)],
      ...received(p), ['Counterparties', e((p.counterparty_count ?? (p.counterparties || []).length).toLocaleString())], ['Tokens held', bal.tokens ? e(bal.tokens.length) : '<span class="hint">not read</span>'],
      ['First seen', e(fmtTime(p.first_seen_in_sample) || '—')], ['Last seen', e(fmtTime(p.last_seen_in_sample) || '—')],
      ['Risk score', r.score != null ? `<span class="xv-score">${e(r.score)}</span><span class="hint"> / 100</span> <span class="${badgeClass(r.band)}">${e(r.band)}</span>` : `<span class="${badgeClass(r.band)}">${e(r.band || '—')}</span>`],
      ['Key flags', flags.length ? flags.map(([c, t]) => `<span class="badge ${c}">${e(t)}</span>`).join(' ') : '<span class="hint">None in this profile</span>']];
    return cells.map(([k, v]) => `<div><small>${k}</small><b>${v}</b></div>`).join('');
  }

  function activity(rows) {
    const dated = rows.filter(t => t.timestamp && (t.direction === 'in' || t.direction === 'out'));
    if (!dated.length) return '<div class="ds-empty">No dated transfers in the profile.</div>';
    const span = (Date.parse(dated.at(-1).timestamp) - Date.parse(dated[0].timestamp)) / 864e5;
    const key = span > 120 ? t => t.timestamp.slice(0, 7) : t => t.timestamp.slice(0, 10);
    const m = new Map();
    for (const t of [...dated].sort((a, b) => a.timestamp.localeCompare(b.timestamp))) { const k = key(t); const v = m.get(k) || {in: 0, out: 0}; v[t.direction]++; m.set(k, v); }
    const ks = [...m.keys()].slice(-40), mx = Math.max(...ks.map(k => m.get(k).in + m.get(k).out));
    const W = 520, H = 170, bw = Math.max(4, Math.min(22, (W - 30) / ks.length - 3));
    const bars = ks.map((k, i) => { const v = m.get(k), x = 24 + i * ((W - 30) / ks.length), hi = v.in / mx * (H - 40), ho = v.out / mx * (H - 40);
      return `<g><title>${e(k)}: ${v.in} in, ${v.out} out</title><rect x="${x}" y="${H - 22 - hi}" width="${bw}" height="${hi}" fill="#4cc38a"></rect>` +
        `<rect x="${x}" y="${H - 22 - hi - ho}" width="${bw}" height="${ho}" fill="#e3b25b"></rect></g>`; }).join('');
    const ticks = [0, Math.floor(ks.length / 2), ks.length - 1].filter((v, i, a) => a.indexOf(v) === i)
      .map(i => `<text x="${24 + i * ((W - 30) / ks.length)}" y="${H - 6}" class="xv-ax">${e(ks[i])}</text>`).join('');
    return `<svg viewBox="0 0 ${W} ${H}" class="xv-chart" role="img" aria-label="Transfers per ${span > 120 ? 'month' : 'day'}, incoming and outgoing">` +
      `<line x1="20" x2="${W}" y1="${H - 22}" y2="${H - 22}" class="xv-base"></line>${bars}${ticks}<text x="20" y="12" class="xv-ax">${mx} max</text></svg>` +
      `<div class="ds-legend"><span><i style="background:#4cc38a"></i>Incoming</span><span><i style="background:#e3b25b"></i>Outgoing</span><span>per ${span > 120 ? 'month' : 'day'}, UTC</span></div>`;
  }

  function donut(p) {
    const vols = (p.volumes || []).map(v => ({a: nameOf(v), c: (v.in_count || 0) + (v.out_count || 0)})).filter(v => v.c).sort((x, y) => y.c - x.c);
    const leftOut = globalThis.volumeExclusionsHtml?.(p) || '';
    if (!vols.length) return '<div class="ds-empty">No qualifying transfers by asset in the profile.' + leftOut + '</div>';
    const top = vols.slice(0, 5); const rest = vols.slice(5).reduce((s, v) => s + v.c, 0); if (rest) top.push({a: 'Other', c: rest});
    const tot = top.reduce((s, v) => s + v.c, 0); let acc = 0; const R = 54, C = 2 * Math.PI * R;
    const arcs = top.map((v, i) => { const len = v.c / tot * C; const s = `<circle r="${R}" cx="70" cy="70" fill="none" stroke="${PAL[i]}" stroke-width="20" stroke-dasharray="${len} ${C - len}" stroke-dashoffset="${-acc}" transform="rotate(-90 70 70)"><title>${e(v.a)}: ${v.c}</title></circle>`; acc += len; return s; }).join('');
    return `<div class="ds-donut"><svg width="140" height="140" role="img" aria-label="Transfers by asset">${arcs}<text x="70" y="68" text-anchor="middle" class="xv-big">${tot.toLocaleString()}</text><text x="70" y="86" text-anchor="middle" class="xv-ax">transfers</text></svg>` +
      `<table class="xv-mini" style="overflow-wrap:anywhere"><tbody>${top.map((v, i) => `<tr><td><i class="xv-dot" style="background:${PAL[i]}"></i>${e(v.a)}</td><td>${v.c.toLocaleString()}</td><td>${(v.c / tot * 100).toFixed(1)}%</td></tr>`).join('')}</tbody></table></div>` +
      '<p class="hint">Share of qualifying transfers by asset. Amounts in different assets are not added together.' + leftOut + '</p>';
  }

  function funding(p, rows) {
    const first = rows.filter(t => t.direction === 'in' && payment(t)).sort(chronologically)[0];
    if (!first) return '<div class="ds-empty">No eligible incoming transfer with a time and amount in this profile.</div>';
    const cp = (p.counterparties || []).find(c => c.address === first.from_address) || {};
    const lab = (cp.labels || [])[0];
    return `<div class="xv-fund" style="overflow-wrap:anywhere"><div><small class="hint">From</small><b class="mono">${addrLink(p.network, first.from_address)}</b>${lab ? ` <span class="badge">${e(lab.label || lab.category)}</span>` : ''}</div>
      <div><small class="hint">Amount</small><b>${e(first.amount + ' ' + nameOf(first))}</b></div><div><small class="hint">Time</small><b>${e(fmtTime(first.timestamp))}</b></div>
      <div><small class="hint">Transaction</small><b>${txLink(p.network, first.tx_hash)}</b></div></div>
      <p class="hint">${(p.coverage || {}).complete_history ? 'Earliest incoming transfer in the full history reported by the source.' : 'Earliest incoming transfer in the retrieved sample; older history may exist. Use Load more transactions for a longer window.'}</p>`;
  }

  function cpMap(p) {
    const cps = (p.counterparties || []).slice(0, 8);
    if (!cps.length) return '<div class="ds-empty">No counterparties in the profile.</div>';
    const W = 520, H = 250, cx = W / 2, cy = H / 2, R = 92;
    const cls = c => /Confirmed|Potential/.test(c.sanctions || '') ? 'bad' : (c.labels || []).length ? 'lab' : '';
    const nodes = cps.map((c, i) => { const a = -Math.PI / 2 + i / cps.length * 2 * Math.PI, x = cx + Math.cos(a) * R * 1.75, y = cy + Math.sin(a) * R;
      const name = ((c.labels || [])[0] || {}).label || short(c.address);
      return `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" class="xv-edge" stroke-width="${1 + Math.min(5, Math.log2(1 + c.interactions))}"></line>` +
        `<g class="xv-cp ${cls(c)}"><title>${e(c.address)}: ${c.in_count} in, ${c.out_count} out</title><circle cx="${x}" cy="${y}" r="15"></circle>` +
        `<text x="${x}" y="${y + (y > cy ? 30 : -21)}" text-anchor="middle" class="xv-lbl">${e(String(name).slice(0, 26))}</text>` +
        `<text x="${x}" y="${y + 4}" text-anchor="middle" class="xv-n">${c.interactions}</text></g>`; }).join('');
    return `<svg viewBox="0 0 ${W} ${H}" class="xv-chart" role="img" aria-label="Top ${cps.length} counterparties by number of transfers">${nodes}` +
      `<circle cx="${cx}" cy="${cy}" r="24" class="xv-centre"></circle><text x="${cx}" y="${cy + 4}" text-anchor="middle" class="xv-n dark">${e(short(p.address).slice(0, 6))}</text></svg>` +
      `<div class="ds-legend"><span><i style="background:#f06a6a"></i>Sanctioned</span><span><i style="background:#e3b25b"></i>Labelled</span><span><i style="background:#6b6f78"></i>No label</span><span>Number = transfers with the wallet</span></div>`;
  }

  function heatmap(rows) {
    const g = Array.from({length: 7}, () => Array(24).fill(0)); let tot = 0;
    for (const t of rows) { if (!t.timestamp) continue; const d = new Date(t.timestamp); if (isNaN(d)) continue; g[(d.getUTCDay() + 6) % 7][d.getUTCHours()]++; tot++; }
    if (!tot) return '<div class="ds-empty">No dated transfers in the profile.</div>';
    const mx = Math.max(...g.flat());
    const cells = g.map((r, di) => `<tr><th scope="row">${DAYS[di]}</th>${r.map((v, h) => `<td style="--v:${v ? 0.18 + v / mx * 0.82 : 0}" title="${DAYS[di]} ${String(h).padStart(2, '0')}:00 UTC: ${v}">${''}</td>`).join('')}</tr>`).join('');
    return `<table class="xv-heat" aria-label="Transfers by weekday and hour, UTC"><thead><tr><th></th>${Array.from({length: 24}, (_, h) => `<th>${h % 3 ? '' : String(h).padStart(2, '0')}</th>`).join('')}</tr></thead><tbody>${cells}</tbody></table>` +
      `<p class="hint">${tot.toLocaleString()} dated transfers; darker gold = more transfers (max ${mx} in one hour slot).</p>`;
  }

  function render() {
    const p = typeof W !== 'undefined' && W && W.profile; if (!p) return;
    $('wKv').classList.remove('hidden');   // the plain figures stay when the strip below cannot be drawn
    const rows = (W.rows && W.rows.length ? W.rows : p.transfers) || [];
    let box = $('xvDash');
    if (!box) { const anchor = $('wKv').closest('.card'); anchor.insertAdjacentHTML('afterend', '<div id="xvDash" class="xv-dash mt" aria-label="Wallet overview"></div>'); box = $('xvDash'); }
    const panel = (t, body, extra = '') => `<div class="card${extra}"><div class="ds-panel-head"><h3>${t}</h3></div>${body}</div>`;
    box.innerHTML = `<div class="ds-strip">${strip(p)}</div>
      <div class="xv-grid">${panel(`Activity <small class="hint">(${sampleWord(p)})</small>`, activity(rows))}${panel('Assets moved', donut(p))}${panel('Earliest funding', funding(p, rows) + milestones(p, rows))}</div>
      <div class="xv-grid two-col">${panel('Counterparty map', cpMap(p))}${panel('Transaction activity (hour × weekday, UTC)', heatmap(rows))}</div>`;
    $('wKv').classList.add('hidden');
  }

  document.addEventListener('DOMContentLoaded', () => {
    const kv = $('wKv'); if (!kv) return;
    new MutationObserver(() => { try { render(); } catch (err) { console.warn('explorer dashboard', err); } }).observe(kv, {childList: true});
  });
  if (typeof window !== 'undefined') window.__explorerviz = {render, views: {strip, milestones, activity, donut, funding, cpMap, heatmap}};
})();
