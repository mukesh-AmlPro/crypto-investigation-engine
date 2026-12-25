// AMLPro S12.21.05: how each factor adds to the risk score, and direct exposure as bars. The figures are those of the tables beside them.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const NAME = {sanctions: 'Sanctions', exposure: 'Exposure', behaviour: 'Behaviour', attribution: 'Attribution', source_reliability: 'Data coverage', relationships: 'Relationships', recency: 'Recency'};
  const RED = '#f06a6a', ORANGE = '#f6a36a', GOLD = '#e3b25b', BLUE = '#7aa7ff', GREY = '#6b6f78';
  const COLOUR = {sanctioned: RED, ransomware: RED, darknet: RED, hack: RED, scam: ORANGE, mixer: ORANGE, gambling: ORANGE, 'law-enforcement-seizure': ORANGE, 'issuer-freeze': ORANGE, exchange: GOLD, custodian: GOLD, defi: BLUE, bridge: BLUE};
  const one = v => String(Math.round(v * 10) / 10);
  const row = (label, from, size, value, colour, cls = '') => `<div class="ds-bar${cls}"><span>${label}</span><div class="ds-bar-track"><div class="ds-bar-fill" style="margin-left:${from}%;width:${size}%;background:${colour}"></div></div><span class="ds-bar-value">${value}</span></div>`;

  // The server adds up score x weight of the factors that could be judged and divides by their weight; a fixed rule can then raise the result.
  function waterfall(r) {
    const used = (r.factors || []).filter(f => f.available && Number.isFinite(f.contribution)), weight = used.reduce((s, f) => s + f.weight, 0), out = (r.factors || []).filter(f => !f.available);
    if (!used.length || !weight || !Number.isFinite(r.score)) return '';
    let at = 0;
    const rows = used.filter(f => f.contribution > 0).sort((a, b) => b.contribution - a.contribution).map(f => { const add = f.contribution * 100 / weight, html = row(e(NAME[f.factor] || f.factor), at, add, '+' + one(add), f.factor === 'sanctions' ? RED : ORANGE); at += add; return html; });
    const zero = used.filter(f => !(f.contribution > 0)).map(f => NAME[f.factor] || f.factor), raised = r.score - at;
    if (Math.abs(raised) >= 0.5) rows.push(raised > 0 ? row('Minimum rule', at, raised, '+' + one(raised), GOLD) : row('Rounding and rules', r.score, -raised, one(raised), GREY));
    return `<h3 style="font-size:14px">What the score is made of</h3><div class="ds-bars" role="group" aria-label="Parts of the risk score; the table lists the factors">${rows.join('')}${row('<b>Risk score</b>', 0, r.score, `<b>${one(r.score)}</b> of 100`, GOLD)}</div>` +
      `<p class="hint">${zero.length ? `Adds nothing: ${e(zero.join(', '))}. ` : ''}${out.length ? `<b>Not judged: ${e(out.map(f => NAME[f.factor] || f.factor).join(', '))}.</b> ` : ''}${raised >= 0.5 ? 'A minimum rule raised the result; the reason stands below. ' : ''}</p>`;
  }

  function exposure(b) {
    const bars = [], seen = new Set();
    for (const [side, label] of [['source_of_funds', 'In'], ['use_of_funds', 'Out']]) for (const [asset, s] of Object.entries((b || {})[side] || {}).sort((x, y) => y[1].transfers - x[1].transfers).slice(0, 3)) {
      const cats = Object.entries(s.by_category || {}).filter(([, v]) => v.share_pct !== null && Number(v.share_pct) > 0).sort((x, y) => (x[0] === 'unknown') - (y[0] === 'unknown') || y[1].share_pct - x[1].share_pct);
      if (!cats.length) continue;
      cats.forEach(([c]) => seen.add(c));
      bars.push(`<div class="ds-bar"><span>${label}, ${e(asset)}</span><div class="ds-bar-track ds-stack">${cats.map(([c, v]) => `<div style="width:${Math.min(100, Number(v.share_pct))}%;background:${COLOUR[c] || GREY}" title="${e(c)} ${e(v.share_pct)}%"></div>`).join('')}</div><span class="ds-bar-value">${e(s.transfers)} ${s.transfers === 1 ? 'transfer' : 'transfers'}</span></div>`);
    }
    return bars.length ? `<div class="ds-bars" role="group" aria-label="Direct exposure by category; the table lists the shares">${bars.join('')}</div><div class="ds-legend" style="margin:8px 0 14px">${[...seen].map(c => `<span><i style="background:${COLOUR[c] || GREY}"></i>${e(c)}</span>`).join('')}</div>` : '';
  }
  globalThis.riskViz = {waterfall, exposure};
})();
