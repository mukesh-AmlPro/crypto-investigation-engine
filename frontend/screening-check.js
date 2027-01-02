// AMLPro S7.21.14: the result of a screening. First the score, the main findings and what to do next; then the exposure, the checks and how the figures came about.
// Every figure and every sentence comes from the saved screening and is the same as in its PDF; nothing is worked out in the browser.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const BANDS = {Critical: 'high', High: 'high', Medium: 'medium', Low: 'low'};
  const LEVELS = {high: 'Flagged', medium: 'Elevated', service: 'Known service', named: 'Other label', contract: 'Contract, no label', unknown: 'Unidentified'};
  const PARTS = {sanctions: 'Sanctions', exposure: 'Counterparty exposure', behaviour: 'Activity patterns', attribution: 'Label on the address', source_reliability: 'Missing data', relationships: 'Flagged relations', recency: 'Recent activity'};
  const num = v => Number(v).toLocaleString('en-US', {maximumFractionDigits: 1});
  const usd = v => v === null || v === undefined ? 'no price' : '$' + Number(v).toLocaleString('en-US', {maximumFractionDigits: v >= 1000 ? 0 : 2});
  const level = x => Object.hasOwn(LEVELS, x) ? x : 'unknown';
  const shade = r => `sck-l-${level(r.level)}${r.shade > 0 && r.shade < 4 ? ` sck-n${Number(r.shade)}` : ''}`;
  const dot = x => `<i class="sck-dot ${typeof x === 'object' ? shade(x) : 'sck-l-' + level(x)}"></i>`;
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const utc = t => /^\d{4}-(0[1-9]|1[0-2])-\d\d/.test(t || '') ? `${t.slice(8, 10)} ${MONTHS[t.slice(5, 7) - 1]} ${t.slice(0, 4)}` : 'not known';
  const grid = (head, rows, right = []) => `<div class="tablewrap"><table><thead><tr>${head.map((h, i) => `<th${right.includes(i) ? ' class="r"' : ''}>${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((v, i) => `<td${right.includes(i) ? ' class="r"' : ''}>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const more = (title, body, open) => `<details class="sck-side"${open ? ' open' : ''}><summary><b>${e(title)}</b></summary>${body}</details>`;
  const safeLink = x => /^https:\/\//.test(x.url || '') ? `<a href="${e(x.url)}" target="_blank" rel="noopener noreferrer">${e(x.text)}</a>` : e(x.text);

  const FILES = [['json', 'JSON'], ['csv', 'Summary CSV'], ['transactions', 'Transactions CSV'], ['counterparties', 'Counterparties CSV'], ['evidence', 'Evidence CSV'], ['graphml', 'Graph (GraphML)'], ['svg', 'Flow picture (SVG)'], ['package', 'Evidence package (ZIP)']];
  // Two reports of one screening. The Advanced one first collects a trace and public records for it, which takes a minute or two.
  const buttons = (kind, id) => id ? `<div class="sck-files"><div class="formrow"><button class="btn sm" type="button" data-sck="pdf" data-kind="${e(kind)}" data-id="${e(id)}">Quick report (PDF)</button><button class="btn secondary sm" type="button" data-sck-adv="1" data-kind="${e(kind)}" data-id="${e(id)}">Advanced report (PDF)</button>` +
    `<button class="btn secondary sm" type="button" data-sck="csv" data-kind="${e(kind)}" data-id="${e(id)}">CSV</button><button class="btn secondary sm" type="button" data-sck="json" data-kind="${e(kind)}" data-id="${e(id)}">JSON</button></div><span class="hint" role="status"></span><div class="sck-more"></div></div>` :
    '<p class="hint">This screening could not be saved, so there is no report to download. Screen again.</p>';

  // The score on a circle from 0 to 100. Without a score the circle is empty and the words say so; it never looks like a good result.
  const LENGTH = 2 * Math.PI * 50;
  function gauge(c) {
    const has = Number.isFinite(c.score), part = has ? Math.max(0, Math.min(100, c.score)) / 100 * LENGTH : 0;
    return `<svg viewBox="0 0 120 120" role="img" aria-label="${has ? `Model score ${e(num(c.score))} of 100, ${e(c.band)}` : 'No score: too little is known'}"><circle class="sck-g0" cx="60" cy="60" r="50"></circle>` +
      `${part ? `<circle class="sck-g1" cx="60" cy="60" r="50" stroke-dasharray="${part.toFixed(2)} ${LENGTH.toFixed(2)}" transform="rotate(-90 60 60)"></circle>` : ''}<text x="60" y="66" class="sck-gn">${has ? e(num(c.score)) : '–'}</text><text x="60" y="82" class="sck-gs">of 100</text></svg>`;
  }

  function hero(c) {
    const has = Number.isFinite(c.score), r = c.rating, cover = {complete: c.kind === 'transaction' ? 'Full payment read' : 'Full history reviewed', partial: 'Partial coverage'}[r.state] || 'Insufficient data';
    return `<section class="sck-hero sck-${has ? BANDS[c.band] || 'none' : 'none'}"><div class="sck-gauge">${gauge(c)}<strong>${has ? e(c.band) : 'Not rated'}</strong><small>${cover}</small></div>` +
      `<div><small>PRIMARY RESULT</small><h2>${e(c.lead.title)}</h2><ul class="sck-points">${c.primary.map(f => `<li>${dot(f.level)}<div><b>${e(f.title)}</b><p>${e(f.text)}</p></div></li>`).join('')}</ul></div></section>`;
  }

  const step = c => `<section class="sck-step sck-s-${c.next_step.situation === 'flagged' && ['High', 'Critical'].includes(c.band) ? 'match' : e(c.next_step.situation)}"><div><small>WHAT SHOULD I DO NEXT?</small><b>${e(c.next_step.title)}</b><small>${e(c.next_step.when)}</small></div><ol>${c.next_step.actions.map(a => `<li>${e(a)}</li>`).join('')}</ol></section>`;
  const facts = c => `<dl class="sck-who">${c.identity.map(f => `<div><dt>${e(f.name)}</dt><dd>${e(f.value)}</dd></div>`).join('')}</dl>`;
  const cards = c => `<dl class="sck-cards">${c.cards.map(f => `<div><dt>${e(f.name)}</dt><dd><b>${e(f.value)}</b><small>${e(f.note)}</small></dd></div>`).join('')}</dl>`;
  // Each answer has a sign of its own shape as well as a colour, and a check that was cut short never gets the tick.
  const SIGN = {high: '!', medium: '–', named: '✓'};
  const statuses = c => `<ul class="sck-status">${c.statuses.map(k => `<li class="sck-q-${level(k.tone)}"><i aria-hidden="true">${SIGN[k.tone] || '·'}</i><div><small>${e(k.name)}</small><b>${e(k.status)}</b><small>${e(k.detail)}</small></div></li>`).join('')}</ul>`;

  // ------------------------------------------------------------------ the exposure on a circle, in three views
  const VIEWS = [['all', 'Overall', 'in and out'], ['incoming', 'Incoming', 'received'], ['outgoing', 'Outgoing', 'sent']];
  const money = v => v >= 1e9 ? `$${(v / 1e9).toFixed(2)}B` : v >= 1e6 ? `$${(v / 1e6).toFixed(2)}M` : v >= 1e4 ? `$${(v / 1e3).toFixed(2)}K` : usd(v);
  // Exact shares of their sum. A part that is too thin to see is not made wider; the table beside it names it.
  function slices(rows) {
    const shown = rows.filter(r => r.share_pct > 0), whole = shown.reduce((a, r) => a + r.share_pct, 0) || 1, at = t => [100 + 84 * Math.sin(2 * Math.PI * t), 100 - 84 * Math.cos(2 * Math.PI * t)].map(v => v.toFixed(3)).join(' ');
    let from = 0;
    return shown.map(r => { const size = r.share_pct / whole, to = from + size, d = size > 0.9999 ? 'M100 16A84 84 0 1 1 99.99 16Z' : `M${at(from)}A84 84 0 ${size > 0.5 ? 1 : 0} 1 ${at(to)}`; from = to; return {row: r, d}; });
  }
  function ring(x, key, word) {
    const rows = x[key], n = rows.reduce((a, r) => a + r.transfers, 0), total = x.basis === 'value' ? money(rows.reduce((a, r) => a + (r.usd || 0), 0)) : String(n);
    return `<svg class="sck-ring" viewBox="0 0 200 200" role="group" aria-label="Exposure by kind of counterparty">${rows.length ? '' : '<circle class="sck-g0" cx="100" cy="100" r="84"></circle>'}` +
      slices(rows).map(s => `<path class="${shade(s.row)}" d="${s.d}" data-sck-cat="${e(s.row.category)}" tabindex="0" role="button" aria-label="${e(s.row.title)}, ${e(s.row.share_text)}"><title>${e(s.row.title)}: ${e(s.row.share_text)}, ${usd(s.row.usd)}, ${e(s.row.transfers)} transfers</title></path>`).join('') +
      `<text x="100" y="101" class="sck-rn">${e(total)}</text><text x="100" y="119" class="sck-gs">${e(x.basis === 'value' ? word : word + ', transfers')}</text></svg>`;
  }
  function circle(x, period, tx) {
    if (!x.transfers) return `<h3>360° wallet exposure</h3><p class="hint">${e(x.basis_note)}</p>`;
    const people = r => grid(['Largest addresses of this kind', 'Direction', 'Value', 'Share', 'Transactions'], r.people.map(p => [`${p.name ? `<b>${e(p.name)}</b>` : ''}<span class="mono">${e(p.address)}</span>`, {in: 'Incoming', out: 'Outgoing', both: 'Both'}[p.way], usd(p.usd), e(p.share_text), p.transactions.map(tx).join(' ')]), [2, 3]);
    const view = ([key, name, word], i) => `<div class="sck-view" data-sck-panel="${key}"${i ? ' hidden' : ''}><div class="sck-360">${ring(x, key, word)}<div>${x[key].length ? grid(['Counterparty', 'Share', 'Value', 'Transfers', 'Addresses'], x[key].map(r => [`<button type="button" class="sck-pick" data-sck-cat="${e(r.category)}" aria-expanded="false">${dot(r)}${e(r.title)}</button>`, `<b>${e(r.share_text)}</b>`, usd(r.usd), e(r.transfers), e(r.counterparties)]), [1, 2, 3, 4]) : `<p class="hint">No ${name.toLowerCase()} transfer was reviewed.</p>`}</div></div>` +
      `${x[key].map(r => `<div class="sck-cat" data-sck-open="${e(r.category)}" hidden><p>${dot(r)}<b>${e(r.title)}</b> · ${e(r.share_text)} of the ${name.toLowerCase()} ${x.basis === 'value' ? 'value' : 'transfers'} · ${LEVELS[level(r.level)]}</p>${people(r)}</div>`).join('')}</div>`;
    return `<section class="sck-circle"><div class="sck-bar0"><h3>360° wallet exposure by ${x.basis === 'value' ? 'transfer value' : 'number of transfers'}</h3><div role="group" aria-label="Direction">${VIEWS.map((v, i) => `<button type="button" class="btn secondary sm" data-sck-view="${v[0]}" aria-pressed="${!i}">${v[1]}</button>`).join('')}</div></div>` +
      `${VIEWS.map(view).join('')}<p class="hint">${e(period)}. Direct transfers only. Choose a kind to see its addresses and transactions. ${e(x.note)}</p></section>`;
  }
  // One click changes what is shown; no figure is read again or worked out anew.
  function pick(button) {
    const box = button.closest('.sck-circle');
    if (button.dataset.sckView) {
      box.querySelectorAll('[data-sck-view]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      box.querySelectorAll('[data-sck-panel]').forEach(p => { p.hidden = p.dataset.sckPanel !== button.dataset.sckView; });
      return;
    }
    const view = button.closest('.sck-view'), kind = button.dataset.sckCat;
    view.querySelectorAll('[data-sck-open]').forEach(p => { p.hidden = p.dataset.sckOpen !== kind || !p.hidden; });
    const open = [...view.querySelectorAll('[data-sck-open]')].some(p => !p.hidden);
    view.querySelectorAll('[data-sck-cat]').forEach(b => { const on = open && b.dataset.sckCat === kind; if (b.hasAttribute('aria-expanded')) b.setAttribute('aria-expanded', String(on)); b.classList.toggle('on', on); });
  }

  const head = (c, kind, id, subject) => `<header class="sck-title"><div><h2>${e(c.title)}</h2><p class="mono">${e(subject)} <button class="btn secondary sm" type="button" data-sck-copy="${e(subject)}">Copy</button>${/^https:\/\//.test(c.address_url || c.tx_url || '') && !['deposit'].includes(kind) ? ` <a href="${e(c.address_url || c.tx_url)}" target="_blank" rel="noopener noreferrer">Open in explorer</a>` : ''}</p></div>${buttons(kind, id)}</header>${facts(c)}`;
  // The platform's own fund-flow canvas: pan, zoom, filters, expanding and the evidence of each line.
  const graph = c => /^[a-z0-9-]+$/.test(c.network || '') ? `<button class="btn secondary sm" type="button" data-sck-graph="${e(c.address)}" data-net="${e(c.network)}">Open the interactive fund-flow graph</button>` : '';
  const links = c => c.links.length ? `<p class="sck-links">${c.links.map(safeLink).join(' · ')}</p>` : '';
  const dates = c => `<ol class="sck-dates">${c.dates.map(d => `<li>${dot(d.level)}<b>${utc(d.at)}</b><span>${safeLink({url: d.url, text: d.text})}</span></li>`).join('')}</ol>`;
  const coverage = c => grid(['Check', 'Status', 'What it covers'], c.checked.map(k => [`<b>${e(k.name)}</b>`, `<span class="sck-state sck-t-${e(String(k.state).toLowerCase().replace(/ /g, '-'))}">${e(k.state)}</span>`, e(k.detail)]));

  function amounts(x, tx) {
    const side = (key, r) => { const f = x[key].find(y => y.category === r.category); return f ? [usd(f.usd), e(f.share_text), e(f.transfers)] : ['–', '–', '–']; };
    return grid(['Counterparty', 'Incoming', 'Share', 'Transfers', 'Outgoing', 'Share', 'Transfers', 'Examples'], x.all.map(r => [`${dot(r)}<b>${e(r.title)}</b>${r.entities.length ? `<small>${r.entities.map(n => e(n.name)).join(', ')}</small>` : ''}`, ...side('incoming', r), ...side('outgoing', r),
      (r.transactions || []).slice(0, 2).map(tx).join(' ')]), [1, 2, 3, 4, 5, 6]) + `<p class="hint">${e(x.basis_note)} ${e(x.note)} ${e(x.risky_means)}</p>`;
  }

  const assets = c => `<p>${e(c.reconciliation.text)}</p>` + grid(['Asset', 'Contract', 'Received', 'Sent', 'Value'], c.exposure.assets.map(a => [e(a.asset), `${a.contract ? `<span class="mono">${e(a.contract)}</span>` : ''}<small>${{issuer: "issuer's contract", native: 'native coin'}[a.identity] || 'contract not verified'}</small>`, e(a.received), e(a.sent), usd(a.usd)]), [2, 3, 4]);
  const past = c => grid(['', 'At screening', 'Before'], c.now_past.map(r => [`<b>${e(r.title)}</b>`, r.now.map(e).join('<br>') + (r.contract ? `<small class="mono">${e(r.contract)}</small>` : ''), r.before.map(e).join('<br>')])
    .concat(c.previous ? [['<b>Last screening</b>', e(c.previous.changes.join(' ')), `${utc(c.previous.screened_at)}: ${Number.isFinite(c.previous.score) ? e(num(c.previous.score)) + ' of 100' : 'no score'}.`]] : []));
  const trade = c => grid(['Question', 'Answer', 'Detail'], c.p2p.map(q => [e(q.question), `<b class="sck-a-${level(q.level)}">${e(q.answer)}</b>`, e(q.detail)])) + '<p class="hint">No score is made from this table. It covers the wallet and not the bank transfer: whether a bank acts on a complaint about that money cannot be predicted here.</p>';
  const patterns = c => grid(['Observed', 'Why it matters', 'Other explanation', 'Ordinary wallets'], c.behaviour.map(b => [`<b>${e(b.title)}</b><small>${e(b.observed)}</small>`, e(b.why), e(b.other_reasons), b.ordinary_percent === null ? 'not measured' : `${e(b.ordinary_percent)} of 100`])) +
    `<p class="hint">${c.cohort ? `Ordinary wallets: ${e(c.cohort.wallets)} active ${e(c.cohort.network)} wallets taken from one block, measured on ${utc(c.cohort.measured)} with rules ${e(c.cohort.rules)}. ` : ''}The patterns do not tell criminal from ordinary wallets and set no minimum score.</p>`;

  function score(c) {
    const weight = c.score_parts.reduce((a, f) => a + (f.available ? f.weight : 0), 0) || 1, r = c.rating;
    const rows = c.score_parts.map(f => ({name: PARTS[f.factor] || f.factor, points: f.available ? f.contribution * 100 / weight : null})).sort((a, b) => (b.points ?? -1) - (a.points ?? -1)), most = Math.max(1, ...rows.map(f => f.points || 0));
    return `<ul class="sck-parts">${rows.map(f => `<li><span>${e(f.name)}</span><div class="sck-bar"><i class="sck-l-part" style="width:${(f.points || 0) * 100 / most}%"></i></div><b>${f.points === null ? 'not assessed' : e(f.points.toFixed(1))}</b></li>`).join('')}</ul>` +
      `<p><b>${Number.isFinite(c.score) ? `Sum of the parts ${e(num(r.base))}${r.minimum ? `; minimum for a ${e(r.minimum.rule)} ${e(num(r.minimum.points))}` : ''}; score ${e(num(c.score))} (${e(c.band)}).` : 'Too few parts could be assessed, so there is no score.'}</b></p>` +
      `${c.factors.length ? `<ul class="hint">${c.factors.map(f => `<li>${e(PARTS[f.factor] || f.factor)}: ${e(f.explanation)}</li>`).join('')}</ul>` : ''}${c.firmness ? `<p class="hint">${e(c.firmness)}</p>` : ''}<p class="hint">${e(c.disclaimer)} ${e(c.score_method)}</p>`;
  }

  function further(c) {
    const own = c.findings.filter(f => !['sanctions', 'freeze', 'exposure', 'pattern'].includes(f.kind)), x = c.safety;
    const list = (title, rows) => rows.length ? more(title, `<ul>${rows.join('')}</ul>`) : '';
    return (own.length ? `<h3>Further findings</h3>${grid(['Finding', 'Source'], own.map(f => [`${dot(f.level)}<b>${e(f.title)}</b><small>${e(f.text)}</small>`, e(f.source)]))}` : '') +
      list(`Copies of known tokens (${x.fake_token_count})`, (x.fake_tokens || []).map(t => `<li><b>${e(t.asset)}</b>: ${e(t.text)} <span class="mono">${e(t.contract)}</span></li>`)) + list(`Look-alike addresses (${x.lookalike_count})`, (x.lookalikes || []).map(a => `<li class="mono">${e(a)}</li>`));
  }

  const analyst = c => more('For analysts', `<p>${e(c.next_step.escalation)}</p>`);

  // One wallet. ``kind`` and ``id`` name the saved screening that the report is made from.
  function wallet(c, kind, id, tx, subject) {
    const x = c.exposure;
    return `<div class="sck">${head(c, kind, id, subject || c.address || '')}${hero(c)}${step(c)}${circle(x, c.sample.from ? `${utc(c.sample.from)} to ${utc(c.sample.to)}, ${c.sample.complete ? 'full history' : 'sample'}` : 'No activity', tx)}${cards(c)}${statuses(c)}<h3>What the result means</h3>${c.explained.map(t => `<p>${e(t)}</p>`).join('')}${links(c)}<p>${graph(c)}</p>${further(c)}` +
      more('Now, and in the past', past(c), true) + (x.transfers ? more('Exposure figures', amounts(x, tx)) + more('From transactions to these figures', assets(c)) : '') + more('P2P trade check', trade(c), ['p2p_buy', 'p2p_sell', 'receiving', 'sending', 'received'].includes(c.purpose)) + (c.behaviour.length ? more('Activity patterns', patterns(c)) : '') +
      more('Dates that matter', dates(c)) + more('How the score was made', score(c)) + more('What was checked', coverage(c), true) + analyst(c) + `<p class="hint">Sources: ${e(c.sources)}${c.safety.network_note ? ' ' + e(c.safety.network_note) : ''}</p></div>`;
  }

  // One transaction: the score is about it and its parties, not about the wallets.
  function transaction(c, id, net, hash) {
    const a = v => v ? (typeof addrLink === 'function' ? addrLink(net, v) : `<span class="mono">${e(v)}</span>`) : 'not stated', lines = xs => xs.map(e).join('<br>');
    return `<div class="sck">${head(c, 'transaction', id, hash || '')}${hero(c)}${step(c)}${cards(c)}${statuses(c)}<h3>What happened, and when</h3>${dates(c)}<h3>What remains unknown</h3><p>${e(c.unknowns.join(' '))}</p>${links(c)}` +
      more('The parties, then and now', grid(['Address', 'On the payment date', 'At screening'], c.parties.map(p => [`${dot(p.level)}${a(p.address)}<small>${e(p.roles.join(', ') || 'party')}: ${e(p.name || p.category)}</small>`, lines(p.then), lines(p.now)])) + '<p class="hint">The middle column rests on archived list editions and freeze events. An address that was not listed on a day was not cleared on that day.</p>', true) +
      (c.transfers.length ? more('What moved', grid(['From', 'To', 'Amount', 'Value then'], c.transfers.map(m => [a(m.from), a(m.to), `${e(m.amount ?? 'unknown')} ${e(m.asset)}`, usd(m.usd)]), [3]), true) : '') +
      more('Signals behind the score', (c.signals.length ? grid(['Points', 'Signal', 'Source', 'Effect'], c.signals.map(s => [e(s.points), `<b>${e(s.title)}</b><small>${e(s.text)}</small>`, e(s.source), e(s.effect)])) : '<p>No signal was found.</p>') + `<p class="hint">The strongest signal alone decides the score of a transaction; signals are not added up. ${e(c.disclaimer)}</p>`) +
      more('What was checked', coverage(c), true) + analyst(c) + `<p class="hint">Sources: ${e(c.sources)}</p></div>`;
  }

  const html = (r, link) => r.check ? wallet(r.check, 'address', r.screening_id, link || (h => `<span class="mono">${e(String(h).slice(0, 10))}…</span>`), r.address) : '';
  const chip = c => !c ? '' : `<span class="sck-chip sck-${Number.isFinite(c.score) ? BANDS[c.band] || 'none' : 'none'}">${Number.isFinite(c.score) ? `Score ${e(num(c.score))} · ${e(c.band)}` : 'No score'}</span>`;

  const NAMES = {transactions: 'transactions.csv', counterparties: 'counterparties.csv', evidence: 'evidence.csv', package: 'evidence.zip'};
  async function save(button) {
    const box = button.closest('.sck-files'), say = box.querySelector('[role="status"]'), format = button.dataset.sck, product = button.dataset.product || 'quick', {kind, id} = button.dataset;
    const path = globalThis.screeningReport && globalThis.screeningReport.reportPath(kind, id, format, product);
    if (!path || button.disabled) return;
    button.disabled = true; say.textContent = 'Preparing the file…';
    try { await downloadGet(path, `amlpro-${product}-${kind}-${id.slice(0, 8)}${NAMES[format] ? '-' + NAMES[format] : '.' + format}`); say.textContent = 'Downloaded. The download is in the audit log.'; }
    catch (err) { say.textContent = err.message; }
    finally { button.disabled = false; }
  }

  // The same screening, no address typed again: collect once, then download. The score of the screening is never changed by it.
  async function advancedReport(button) {
    const box = button.closest('.sck-files'), say = box.querySelector('[role="status"]'), {kind, id} = button.dataset;
    if (button.disabled || !globalThis.screeningReport.reportPath(kind, id, 'pdf', 'advanced')) return;
    button.disabled = true; say.textContent = 'Collecting the evidence: trace, related addresses and public records. This can take two minutes…';
    try {
      const d = await api(`/api/v1/intel/screen/advanced/${kind}/${id}`, {method: 'POST'});
      const weak = Object.values(d.parts).filter(x => x !== 'Completed').length;
      box.querySelector('.sck-more').innerHTML = `<div class="formrow">${FILES.filter(f => f[0] !== 'svg' || kind !== 'transaction').map(f => `<button class="btn secondary sm" type="button" data-sck="${f[0]}" data-product="advanced" data-kind="${e(kind)}" data-id="${e(id)}">${f[1]}</button>`).join('')}</div>`;
      button.dataset.sck = 'pdf'; button.dataset.product = 'advanced'; button.disabled = false;
      await save(button);
      say.textContent += ` Evidence version ${d.version}${weak ? `; ${weak} part${weak === 1 ? ' is' : 's are'} incomplete or not available, and the report says which` : ''}.`;
    } catch (err) { say.textContent = err.message; }
    finally { button.disabled = false; delete button.dataset.sck; }
  }

  globalThis.screeningCheck = {html, chip, save, advancedReport, wallet, transaction, slices, pick};
  if (typeof document !== 'undefined' && document.addEventListener) document.addEventListener('click', ev => { const b = ev.target.closest && ev.target.closest('[data-sck],[data-sck-adv]'); if (b) (b.dataset.sckAdv ? advancedReport : save)(b);
    const g = ev.target.closest && ev.target.closest('[data-sck-graph]'); if (g && typeof openCanvas === 'function') { location.hash = '#flow'; openCanvas(g.dataset.net, g.dataset.sckGraph, {focusIfPresent: true}); }
    const v = ev.target.closest && ev.target.closest('[data-sck-view],[data-sck-cat]'); if (v) pick(v);
    const c = ev.target.closest && ev.target.closest('[data-sck-copy]'); if (c && navigator.clipboard) navigator.clipboard.writeText(c.dataset.sckCopy).then(() => { c.textContent = 'Copied'; setTimeout(() => { c.textContent = 'Copy'; }, 1500); }); });
  if (typeof document !== 'undefined' && document.addEventListener) document.addEventListener('keydown', ev => { const v = (ev.key === 'Enter' || ev.key === ' ') && ev.target.matches && ev.target.matches('path[data-sck-cat]') && ev.target; if (v) { ev.preventDefault(); pick(v); } });
})();
