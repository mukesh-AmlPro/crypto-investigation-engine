// AMLPro S7.21.14: the short answer of a screening. A ring with the score, the exposure in percent by kind of counterparty, what the address is known as,
// what was checked, and the report to download. Every figure comes from the saved screening; nothing is worked out in the browser.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const BANDS = {Critical: 'high', High: 'high', Medium: 'medium', Low: 'low'};
  const LEVELS = ['high', 'medium', 'service', 'named', 'contract', 'unknown'];
  const num = v => Number(v).toLocaleString('en-US', {maximumFractionDigits: 1});
  const usd = v => v === null || v === undefined ? '—' : '$' + Number(v).toLocaleString('en-US', {maximumFractionDigits: v >= 100 ? 0 : 2});
  const pct = r => r.share_pct === null || r.share_pct === undefined ? 'no price' : r.share_pct === 0 && r.usd > 0 ? 'under 0.01%' : Number(r.share_pct).toLocaleString('en-US', {maximumFractionDigits: 2}) + '%';
  const level = x => LEVELS.includes(x) ? x : 'unknown';

  // Without a score the ring stays grey, holds a dash and says so. It never looks like a good result.
  function ring(c) {
    const has = Number.isFinite(c.score), r = 52, all = 2 * Math.PI * r, part = has ? all * Math.max(0, Math.min(100, c.score)) / 100 : 0;
    return `<svg class="sck-ring sck-${has ? BANDS[c.band] || 'none' : 'none'}" viewBox="0 0 128 128" role="img" aria-label="${has ? `Risk score ${e(num(c.score))} of 100, ${e(c.band)}` : 'No risk score: too little is known'}">` +
      `<circle class="sck-track" cx="64" cy="64" r="${r}"></circle>${part ? `<circle class="sck-part" cx="64" cy="64" r="${r}" stroke-dasharray="${part.toFixed(1)} ${(all - part).toFixed(1)}" transform="rotate(-90 64 64)"></circle>` : ''}` +
      `<text x="64" y="68" text-anchor="middle" class="sck-num">${has ? e(num(c.score)) : '–'}</text><text x="64" y="86" text-anchor="middle" class="sck-sub">${has ? 'of 100' : 'no score'}</text></svg>`;
  }

  const bar = (rows, label) => `<div class="sck-bar" role="img" aria-label="${e(label)}: ${e(rows.filter(r => r.share_pct > 0).map(r => r.title + ' ' + pct(r)).join(', ') || 'no shares')}">` +
    rows.filter(r => r.share_pct > 0).map(r => `<i class="sck-l-${level(r.level)}" style="width:${Math.min(100, r.share_pct)}%"></i>`).join('') + '</div>';

  function side(title, rows, tx, open) {
    if (!rows || !rows.length) return '';
    const list = rows.map(r => `<tr><td><i class="sck-dot sck-l-${level(r.level)}"></i>${e(r.title)}${r.entities.length ? `<small>${r.entities.map(x => e(x.name)).join(', ')}</small>` : ''}</td><td class="sck-pct">${pct(r)}</td><td>${usd(r.usd)}</td>` +
      `<td>${e(r.transfers)}</td><td class="sck-tx">${(r.transactions || []).slice(0, 2).map(tx).join(' ')}</td></tr>`).join('');
    return `<details class="sck-side"${open ? ' open' : ''}><summary><b>${e(title)}</b>${bar(rows, title)}</summary><div class="tablewrap"><table><thead><tr><th>Kind of counterparty</th><th>Share</th><th>Value</th><th>Transfers</th><th>Examples</th></tr></thead><tbody>${list}</tbody></table></div></details>`;
  }

  function knownAs(n) {
    const name = n.known ? `<b>${e(n.name)}</b>${n.category ? ' · ' + e(n.category) : ''}<small>${e(n.source || 'source not recorded')}${n.classification ? ', ' + e(String(n.classification).toLowerCase()) : ''}</small>` : e(n.text);
    return `<p class="sck-fact"><span>Known as</span><span>${name}</span></p>` + (n.contract_type ? `<p class="sck-fact"><span>Contract type</span><span>${e(n.contract_type)}</span></p>` : '') +
      (n.warnings || []).map(w => `<p class="sck-fact"><span>Warning</span><span><b>${e(w.title)}</b> · ${e(w.label)}<small>${e(w.source || '')}</small></span></p>`).join('');
  }

  const buttons = (kind, id) => id ? `<div class="formrow sck-files"><button class="btn sm" type="button" data-sck="pdf" data-kind="${e(kind)}" data-id="${e(id)}">Download PDF report</button><button class="btn secondary sm" type="button" data-sck="csv" data-kind="${e(kind)}" data-id="${e(id)}">CSV</button>` +
    `<button class="btn secondary sm" type="button" data-sck="json" data-kind="${e(kind)}" data-id="${e(id)}">JSON</button><span class="hint" role="status"></span></div>` : '<p class="hint">This screening could not be saved, so there is no report to download. Screen again.</p>';
  const checks = list => `<ul class="sck-checks" aria-label="What was checked">${list.map(k => `<li class="${k.done ? 'done' : ''}"><b>${k.done ? '✓' : '–'} ${e(k.name)}</b><small>${k.done ? '' : 'Not done. '}${e(k.detail)}</small></li>`).join('')}</ul>`;
  const found = c => (c.findings.length ? `<h3>What was found</h3><ul class="sck-found">${c.findings.map(f => `<li><i class="sck-dot sck-l-${level(f.level)}"></i><b>${e(f.title)}.</b> ${e(f.text)}</li>`).join('')}</ul>` : '') +
    `<h3>What to do next</h3><ul class="sck-next">${c.actions.map(a => `<li>${e(a)}</li>`).join('')}</ul>`;
  const top = (c, middle) => `<div class="sck-top"><div class="sck-score">${ring(c)}<b class="sck-band">${e(c.band)}</b></div><div class="sck-main"><p class="sck-head">${e(c.headline)}</p>${middle}</div>${checks(c.checked)}</div>`;
  const fact = (k, v) => `<p class="sck-fact"><span>${e(k)}</span><span>${v}</span></p>`;
  const copy = a => `<button class="btn secondary sm" type="button" data-sck-copy="${e(a)}">Copy address</button>`;
  const utc = t => t ? e(String(t).slice(0, 16).replace('T', ' ')) + ' UTC' : 'not known';

  function safetyHtml(x) {
    const fake = (x.fake_tokens || []).map(t => `<li><b>${e(t.asset)}</b>: ${e(t.text)} <span class="mono">${e(t.contract)}</span></li>`).join(''), alike = (x.lookalikes || []).map(a => `<li class="mono">${e(a)}</li>`).join('');
    return (fake ? `<details class="sck-side"><summary><b>Copies of known tokens (${e(x.fake_token_count)})</b></summary><ul>${fake}</ul></details>` : '') + (alike ? `<details class="sck-side"><summary><b>Look-alike addresses (${e(x.lookalike_count)})</b></summary><ul>${alike}</ul></details>` : '');
  }

  // One wallet. ``kind`` and ``id`` name the saved screening that the report is made from.
  function wallet(c, kind, id, tx) {
    const x = c.exposure, s = c.sample, b = c.balance, fr = c.safety.freeze, prev = c.previous;
    const middle = knownAs(c.entity) + fact('Sanctions lists', `<b>${e({'Confirmed sanctions address match': 'On an official list', 'No match found': 'Not listed', 'Insufficient data': 'Not checked'}[c.sanctions.classification] || c.sanctions.classification)}</b>`) +
      (fr.coins ? fact('Coin freeze', `<b>${e({frozen: 'Frozen by the issuer', not_frozen: 'Not frozen now', unknown: 'Could not be read'}[fr.state])}</b> · ${e(fr.coins)}`) : '') +
      (x.risky_pct.all === null ? '' : fact('Risky exposure', `<b>${pct({share_pct: x.risky_pct.all})}</b> of the ${x.basis === 'value' ? 'value' : 'transfers'} · in ${x.risky_pct.incoming === null ? '—' : pct({share_pct: x.risky_pct.incoming})} · out ${x.risky_pct.outgoing === null ? '—' : pct({share_pct: x.risky_pct.outgoing})}`)) +
      (x.identified_pct === null ? '' : fact('Counterparties known', `<b>${e(num(x.identified_pct))}%</b> of the ${x.basis === 'value' ? 'value' : 'transfers'}`)) +
      (b && b.read ? fact('Balance now', `${e(b.amount)} ${e(b.asset)}${b.total_usd !== null ? ` · about ${usd(b.total_usd)} with tokens` : ''}`) : '') +
      (s.read ? fact('Activity read', `${e(s.transactions)} transactions, ${s.from ? utc(s.from) + ' to ' + utc(s.to) : 'no dates'}${s.complete ? '' : ' (newest only)'}`) : '') +
      (prev ? fact('Last screening', `${utc(prev.screened_at)}. ${e(prev.changes.join(' '))}`) : '');
    return `<div class="sck">${top(c, middle)}${found(c)}` +
      (x.transfers ? '<h3>Exposure</h3>' + side('All transfers that were read', x.all, tx, true) + side('Where the money came from', x.incoming, tx, true) + side('Where the money went', x.outgoing, tx, true) + `<p class="hint">${e(x.basis_note)} The shares describe the past of the wallet; they do not say that the same share of a new payment is risky. ${e(x.note)}</p>` : `<p class="hint">${e(x.basis_note)}</p>`) +
      safetyHtml(c.safety) + (c.safety.network_note ? `<p class="hint">${e(c.safety.network_note)}</p>` : '') +
      `<details class="sck-side"><summary><b>What the score is made of</b></summary>${globalThis.riskViz ? globalThis.riskViz.waterfall({score: c.score, factors: c.score_parts}) : ''}${c.factors.length ? `<ul>${c.factors.map(f => `<li><b>${e(f.factor.replace(/_/g, ' '))}</b>. ${e(f.explanation)}</li>`).join('')}</ul>` : ''}` +
      `${c.minimum_rules.map(t => `<p class="notice">${e(t)}</p>`).join('')}${c.firmness ? `<p class="hint">${e(c.firmness)}</p>` : ''}<p class="hint">${e(c.disclaimer)} ${e(c.score_method)}</p></details>` + buttons(kind, id) + '</div>';
  }

  // One transaction: the score is about it and its parties, not about the wallets.
  function transaction(c, id, net) {
    const t = c.transaction, a = v => v ? (typeof addrLink === 'function' ? addrLink(net, v) : `<span class="mono">${e(v)}</span>`) : 'not given';
    const middle = fact('State', `<b>${t.executed === false ? 'Failed: nothing moved' : t.executed ? 'Went through' : 'Not given by the source'}</b>`) + fact('Time', utc(t.time)) + fact('Value then', c.total_usd === null ? 'No market price was available' : usd(c.total_usd)) +
      fact('Fee', t.fee === null || t.fee === undefined ? 'Not given' : `${e(t.fee)} ${e(t.fee_asset || '')}`) + fact('Parties', e(c.party_count));
    const grid = (head, rows) => `<div class="tablewrap"><table><thead><tr>${head.map(h => `<th>${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(v => `<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    return `<div class="sck">${top(c, middle)}${found(c)}<h3>Who took part</h3>` + grid(['Address', 'Role', 'Known as', 'Sanctions lists'], c.parties.map(p => [`<i class="sck-dot sck-l-${level(p.level)}"></i>${a(p.address)}`, e(p.roles.join(', ') || 'not known'), e(p.name || p.category), e(p.sanctions)])) +
      (c.transfers.length ? '<h3>What moved</h3>' + grid(['From', 'To', 'Amount', 'Value then'], c.transfers.map(m => [a(m.from), a(m.to), `${e(m.amount ?? 'unknown')} ${e(m.asset)}`, usd(m.usd)])) : '') + `<p class="hint">${e(c.disclaimer)}</p>` + buttons('transaction', id) + '</div>';
  }

  function html(r, link) {
    if (!r.check) return '';
    return `<div class="formrow sck-id">${copy(r.address)}${r.screening_id ? `<span class="hint">Screening ${e(String(r.screening_id).slice(0, 8).toUpperCase())}</span>` : ''}${r.check.purpose !== 'general' ? `<span class="hint">${e(r.check.purpose_title)}</span>` : ''}</div>` +
      wallet(r.check, 'address', r.screening_id, link || (h => `<span class="mono">${e(String(h).slice(0, 10))}…</span>`));
  }

  const chip = c => !c ? '' : `<span class="sck-chip sck-${Number.isFinite(c.score) ? BANDS[c.band] || 'none' : 'none'}">${Number.isFinite(c.score) ? `Score ${e(num(c.score))} · ${e(c.band)}` : 'No score'}</span>`;

  async function save(button) {
    const say = button.parentElement.querySelector('[role="status"]'), format = button.dataset.sck, path = globalThis.screeningReport && globalThis.screeningReport.reportPath(button.dataset.kind, button.dataset.id, format);
    if (!path || button.disabled) return;
    button.disabled = true; say.textContent = 'Preparing the report…';
    try { await downloadGet(path, `amlpro-kyt-${button.dataset.kind}-${button.dataset.id.slice(0, 8)}.${format}`); say.textContent = 'Downloaded. The download is in the audit log.'; }
    catch (err) { say.textContent = err.message; }
    finally { button.disabled = false; }
  }

  globalThis.screeningCheck = {html, chip, ring, save, wallet, transaction};
  if (typeof document !== 'undefined' && document.addEventListener) document.addEventListener('click', ev => { const b = ev.target.closest && ev.target.closest('[data-sck]'); if (b) save(b);
    const c = ev.target.closest && ev.target.closest('[data-sck-copy]'); if (c && navigator.clipboard) navigator.clipboard.writeText(c.dataset.sckCopy).then(() => { c.textContent = 'Copied'; setTimeout(() => { c.textContent = 'Copy address'; }, 1500); }); });
})();
