// AMLPro S3.13, S3.14, S4.14, S5.9, S5.10, S5.10.01: one bounded investigation run, wallets side by side, a past balance, execution evidence, a transaction in order,
// lending positions and tokens of real-world assets. Cards of protocolchecks.js.
'use strict';
(function () {
  const {CARDS, kit: {e, who, row, hints, table, when, foot, span, field}} = protocolChecksUi;
  const WALLET = /^[^\s<>"']{2,130}$/, HASH = /^0x[0-9a-fA-F]{64}$/, ADDRESS = /^0x[0-9a-fA-F]{40}$/, post = (url, body) => api(url, {method: 'POST', body: JSON.stringify(body)});
  const badge = (text, warn) => `<span class="badge${warn ? ' b-warn' : ''}">${e(text)}</span>`, plain = xs => xs.length ? '<ul>' + xs.map(x => `<li style="overflow-wrap:anywhere">${x}</li>`).join('') + '</ul>' : '';
  const names = xs => (xs || []).map(l => `${l.label} (${l.classification}, ${l.source})`).join('; '), tx = (net, h) => h ? txLink(net, h) : 'not given';
  const sums = xs => xs.map(a => `${e(a.amount)} ${e(a.asset)}`).join('<br>') || 'no amount', none = '<p class="hint">None in what was read.</p>';
  const state = p => badge(p.state, p.state !== 'read') + (p.reason ? ` <small class="hint">${e(p.reason)}</small>` : '');

  // ---------------------------------------------------------------- one run
  function pathsHtml(net, title, x) {
    return `<h4>${title}</h4>` + (x.paths.length ? x.paths.map(p => `<details><summary style="min-height:24px;overflow-wrap:anywhere">${p.path.map(a => e(a.slice(0, 8) + '…' + a.slice(-4))).join(' → ')}: at most ${p.amounts.map(a => `${e(a.at_most)} ${e(a.asset)}`).join(', ')}</summary>` +
      plain(p.legs.map(l => `${who(net, l.from)} to ${who(net, l.to)}: ${l.transfers.map(t => `${e(t.amount)} ${e(t.asset)}, ${when(t.timestamp)}, ${tx(net, t.tx_hash)}`).join('; ')}`)) + (p.time_order_unverified ? '<p class="hint">Some transfers have no time, so the order is not checked.</p>' : '') + '</details>').join('') +
      (x.found > x.paths.length ? `<p class="hint">${e(x.found - x.paths.length)} more are not shown.</p>` : '') : none);
  }
  const flagged = (net, title, xs) => xs == null ? `<p class="hint">${title}: not read, so unknown.</p>` : `<h4>${title}</h4>` + (xs.length ? plain(xs.map(x => `${who(net, x.address)} ${e(x.sanctions)}${(x.labels || []).length ? ', ' + e(x.labels.map(l => l.label || l).join(', ')) : ''}, ${e(x.nearest_hop)} step(s) away`)) : none);
  function investigateHtml(d) {
    const p = d.parts, net = d.network, f = p.funding.first_funder, s = p.sources_and_uses, people = xs => xs.length ? table(['Address', 'Transfers', 'Amounts', 'Known about it'], xs.map(x => [who(net, x.address), e(x.transfers), sums(x.assets),
      `${e(names(x.labels) || 'no label')}<br><small class="hint">Sanctions list: ${e(p.risk.sanctions === 'not checked' ? 'not checked' : x.sanctions || 'not checked')}</small>`])) : none;
    return `<p><b>${who(net, d.address)}</b></p><div class="notice"><b>What is missing</b>${plain(d.gaps.map(e)) || ' Nothing was reported missing inside the limits of this run.'}</div>` +
      `<h3>First funding ${state(p.funding)}</h3>` + (f ? `<p>${who(net, f.address)} sent ${e(f.amount)} ${e(f.asset)} on ${when(f.timestamp)} (${tx(net, f.tx_hash)}): ${e(f.scope)}.${(f.labels || []).length ? ' ' + e(f.labels.map(l => l.label).join(', ')) : ''}</p>` : '<p class="hint">Not known.</p>') +
      `<h3>Sources and uses ${state(s)}</h3>` + (s.sources ? `<h4>Came from (${e(s.sources.length)} of ${e(s.sources_total)})</h4>${people(s.sources)}<h4>Went to (${e(s.uses.length)} of ${e(s.uses_total)})</h4>${people(s.uses)}` : '') +
      `<h3>Main paths of two steps ${state(p.paths)}</h3>` + (p.paths.out ? pathsHtml(net, 'Away from the wallet', p.paths.out) + pathsHtml(net, 'Towards the wallet', p.paths.in) : '') +
      `<h3>Bridge transfers ${state(p.bridges)}</h3>` + (p.bridges.transfers ? p.bridges.transfers.length ? table(['Bridge', 'Direction', 'Amount', 'When', 'Transaction'], p.bridges.transfers.map(b => [e(b.bridge), e(b.direction), `${e(b.amount)} ${e(b.asset)}`, when(b.timestamp), tx(net, b.tx_hash)])) : none : '') +
      `<h3>Risk evidence ${state(p.risk)}</h3>` + row('This wallet', `Sanctions list: ${e(p.risk.sanctions)}; labels: ${e(names(p.risk.labels) || 'none in AMLPro')}`) + row('Risk band on the wallet page', e(p.risk.band || 'unknown')) +
      plain(p.risk.factors.map(x => e(x.explanation || x.factor))) + flagged(net, 'Flagged addresses the money may have come from', p.risk.flagged_sources) + flagged(net, 'Flagged addresses the money may have reached', p.risk.flagged_uses) +
      '<h3>Keep it</h3><div class="formrow"><input class="field" id="investigateCase" aria-label="Case ID, optional" placeholder="Case ID (optional)" maxlength="200" style="flex:1 1 220px;min-width:0"><button class="btn secondary" type="button" data-investigate-save="1">Save this result</button></div>' +
      '<div id="investigateSaved" role="status" aria-live="polite"></div>' + hints(d.limits) + `<p class="hint">Limits of this run: ${e(d.bounds.hops)} steps, ${e(d.bounds.wallets)} wallets, ${e(d.bounds.seconds)} seconds. ${when(d.generated_at)}</p>`;
  }
  async function saveInvestigation(event, d) {
    const b = event.target.closest('[data-investigate-save]');
    if (!b || !d) return;
    const say = $('investigateSaved'), id = $('investigateCase').value.trim(), {graph, ...rest} = d;
    b.disabled = true; say.textContent = 'Saving…';
    try {
      const saved = await post('/api/v1/workspace/investigations', {title: `Investigation of ${d.address}`.slice(0, 180), network: d.network, address: d.address, notes: '', snapshot: {kind: 'bounded_investigation', ...rest}, graph: graph || {}});
      say.textContent = `Saved as ${saved.id} under Investigations.`;
      if (id) {
        try { await post(`/api/v1/cases/${encodeURIComponent(id)}/links`, {kind: 'investigation', network: d.network, reference: saved.id, note: 'Bounded investigation run'}); say.textContent += ' Linked to the case.'; }
        catch (err) { say.textContent += ' It is not linked to the case: ' + err.message; }
      }
    } catch (err) { b.disabled = false; say.textContent = 'Not saved. ' + err.message; }
  }

  // ---------------------------------------------------------------- side by side
  function stepsHtml(d, short) {  // S3.18: the same steps in the same order
    const one = (t, wait) => `${when(t.timestamp)}<br>${e(t.direction)} ${e(t.amount)} ${e(t.asset)}, ${tx(d.network, t.tx_hash)}<br><small class="hint">wait before it: ${e(wait || 'unknown')}</small>`;
    return '<h3>The same steps in the same order?</h3>' + d.pairs.map(p => {
      const s = p.steps, names = p.wallets.map(short);
      if (!s) return `<p>${names.join(' and ')}: ${badge('unknown', true)} one of the two was not read.</p>`;
      return `<p>${names.join(' and ')}: ${badge(s.state, s.state === 'similar order')} ${e(s.statement)}</p>` + (s.stretch.length ? `<details><summary style="min-height:24px">The matching stretch (${e(s.stretch.length)} steps${s.skipped.some(Boolean) ? `; ${s.skipped.map(e).join(' and ')} other steps between them` : ''})</summary>` +
        table(['#', 'First wallet', 'Second wallet'], s.stretch.map((x, i) => [i + 1, one(x.wallets[0], x.wait[0]), one(x.wallets[1], x.wait[1])])) + '</details>' : '');
    }).join('') + `<p class="hint">${e(d.steps_rule)}</p>`;
  }
  function compareHtml(d) {
    const net = d.network, short = a => e(a.slice(0, 8) + '…' + a.slice(-4)), warn = {'strong lead': true, unknown: true};
    return (d.not_read.length ? `<div class="notice">Not read, so unknown: ${d.not_read.map(x => `${who(net, x.address)} (${e(x.reason)})`).join('; ')}</div>` : '') +
      '<h3>Pairs</h3>' + table(['Wallets', 'Lead', 'Why', 'Days both were active', 'Active in the same period'], d.pairs.map(p => [p.wallets.map(short).join('<br>'), badge(p.lead, warn[p.lead]), p.reasons.map(e).join('<br>') || 'nothing found', e(p.shared_days ?? 'unknown'), p.same_period == null ? 'unknown' : p.same_period ? 'yes' : 'no'])) +
      plain(Object.entries(d.rules).map(([k, v]) => `<b>${e(k)}</b>: ${e(v)}`)) + stepsHtml(d, short) +
      '<h3>Side by side</h3>' + table(['Wallet', 'Read', 'Active', 'Counterparties', 'First funder', 'Known services', 'Known about it'], d.wallets.map(w => !w.read ? [who(net, w.address), badge('not read', true), 'unknown', 'unknown', 'unknown', 'unknown', ''] : [who(net, w.address), `${e(w.transfers)} transfers, ${w.whole_history ? 'whole history' : 'newest part only'}`,
        w.first_day ? `${e(w.first_day)} to ${e(w.last_day)}, ${e(w.active_days)} day(s)` : 'no dated transfer', e(w.counterparties), w.first_funder ? `${who(net, w.first_funder.address)}<br><small class="hint">${e(w.first_funder.scope)}</small>` : 'not known',
        w.services.filter(s => s.labels.length).map(s => e(s.labels.map(l => l.label).join(', '))).join('<br>') || 'none', `${e(names(w.labels) || 'no label')}<br><small class="hint">Sanctions list: ${e(d.sanctions_checked ? w.sanctions : 'not checked')}</small>`])) +
      '<h3>Shared counterparties</h3>' + (d.shared.length ? table(['Address', 'What it is', ...d.wallets.map((w, i) => `Wallet ${i + 1}`)], d.shared.map(s => [who(net, s.address), `${s.service && (s.labels || []).length ? badge('known service') + ' ' : ''}${e(names(s.labels) || 'no label')} ${typeof codeBadge === 'function' ? codeBadge(s.code) : ''}<br><small class="hint">Sanctions list: ${e(d.sanctions_checked ? s.sanctions : 'not checked')}</small>`,
        ...d.wallets.map(w => { const m = s.wallets.find(x => x.address === w.address); return m ? `in ${e(m.in)}, out ${e(m.out)}<br><small class="hint">${when(m.first)} to ${when(m.last)}</small>` : w.read ? 'no' : 'unknown'; })])) : none) + (d.shared_omitted ? `<p class="hint">${e(d.shared_omitted)} more are not shown.</p>` : '') +
      hints(d.notes) + `<p class="hint">${when(d.retrieved_at)}</p>`;
  }

  // ---------------------------------------------------------------- a past balance
  const historyHtml = d => row('Block', `${e(d.block)}, ${when(d.block_time)}${d.asked_day ? ` (the last block of ${e(d.asked_day)}, UTC)` : ''}`) + (d.unread ? `<div class="notice">${e(d.unread)} amount(s) could not be read. That is not zero.</div>` : '') +
    table(['Asset', 'Held then', 'Contract'], d.balances.map(b => [`${e(b.asset)}<br><small class="hint">${e(b.listed)}</small>`, b.state === 'read' ? e(b.amount) : `${badge(b.state, b.state === 'not readable')} <small class="hint">${e(b.reason)}</small>`, b.contract ? who(d.network, b.contract) : 'own coin'])) + hints(d.notes) + foot(d);

  // ---------------------------------------------------------------- execution evidence
  const evidenceHtml = d => (d.not_read.length ? `<div class="notice"><b>Not in the evidence:</b> ${d.not_read.map(e).join('; ')}</div>` : '<p><b>Every part was read.</b></p>') + table(['Part', 'State'], Object.entries(d.parts).map(([k, v]) => [e(k.replace(/_/g, ' ')), state(v)])) +
    plain(d.checks.map(c => `${e(c.check)} ${badge(c.result, c.result !== 'agrees')}`)) + `<div class="formrow"><button class="btn secondary" type="button" data-evidence-file="1">Download evidence (JSON)</button></div><p class="hint">The file is a new read with the full content and its SHA-256. It counts as one search and is recorded in the audit log.</p>` +
    '<div id="executionFile" role="status" aria-live="polite"></div>' + hints(d.limitations) + `<p class="hint">Source: ${e(d.source)} · ${when(d.generated_at)}</p>`;
  async function evidenceFile(event, d) {
    const b = event.target.closest('[data-evidence-file]');
    if (!b || !d) return;
    b.disabled = true; $('executionFile').textContent = 'Making the file…';
    try { await downloadGet(`/api/v1/intel/execution-evidence/${encodeURIComponent(d.network)}/${encodeURIComponent(d.tx_hash)}/export`, `amlpro-execution-${d.network}-${d.tx_hash.slice(0, 12)}.json`); $('executionFile').textContent = 'File downloaded.'; }
    catch (err) { $('executionFile').textContent = 'No file was made. ' + err.message; } finally { b.disabled = false; }
  }

  // ---------------------------------------------------------------- one transaction in order
  function reconstructionHtml(d) {
    const net = d.network, s = d.sender, f = s.first_funder, tag = a => { const l = (d.labels[a] || [])[0]; return who(net, a) + (l ? `<br><small class="hint">${e(l.label)} (${e(l.source)})</small>` : '') + (d.sanctioned.includes(a) ? ' ' + badge('on the sanctions list', true) : ''); };
    return (d.documented ? `<div class="notice">A public analysis names this transaction: <b>${e(d.documented.incident)}</b>, ${e(d.documented.date)} (${e(d.documented.source)}).</div>` : '') + (d.gaps.length ? `<div class="notice"><b>What is missing</b>${plain(d.gaps.map(e))}</div>` : '') +
      row('Transaction', `${e(d.status)}, block ${e(d.block)}, ${when(d.block_time)}`) + row('Sender', tag(s.address)) + row('Earlier transactions of the sender', e(s.transactions_before ?? 'unknown')) + row('Balance before', s.balance_before == null ? 'unknown' : `${e(s.balance_before)}`) +
      row('Funded by', f ? `${tag(f.address)} ${e(f.amount)} ${e(f.asset)}, ${when(f.timestamp)}, ${tx(net, f.tx_hash)} (${e(f.scope)})` : 'not known') +
      '<h3>Flash loans</h3>' + (d.flash_loans.length ? table(['Lender', 'Form', 'Amount'], d.flash_loans.map(l => [tag(l.lender), e(l.family), `${e(l.amount ?? 'unknown amount of')} ${e(l.symbol || l.asset || 'unknown token')}`])) : '<p class="hint">No flash loan event of a known form.</p>') +
      '<h3>New contracts</h3>' + plain([...d.contracts_made.map(m => `${tag(m.address)} was made in this transaction by ${who(net, m.by)}`), ...d.called_contracts.filter(c => c.new).map(c => `${tag(c.address)} was made ${e(c.blocks_before)} block(s) before, in block ${e(c.created_block)}`)]) +
      `<p class="hint">${e(d.called_contracts.filter(c => c.new === false).length)} called contract(s) were older; the age of ${e(d.called_contracts.filter(c => c.new == null).length)} is unknown.</p>` +
      `<h3>Value moves in order</h3>` + (d.moves.length ? table(['Step', 'From', 'To', 'Amount'], d.moves.map(m => [e(m.step), m.kind === 'created' ? 'new tokens' : tag(m.from), m.kind === 'destroyed' ? 'destroyed' : tag(m.to), `${e(m.amount ?? 'unknown amount of')} ${e(m.symbol || m.asset || '')}`])) : '<p class="hint">Nothing moved.</p>') +
      (d.moves_total > d.moves.length ? `<p class="hint">The first ${e(d.moves.length)} of ${e(d.moves_total)}.</p>` : '') +
      (d.net_receivers.length ? `<h3>Who had more afterwards</h3>${d.net_complete ? '' : '<p class="hint">Not complete: some moves or amounts are missing.</p>'}` + table(['Address', 'More of'], d.net_receivers.map(n => [tag(n.address), n.received.map(x => `${e(x.amount)} ${e(x.symbol || x.asset || '')}`).join('<br>')])) : '') +
      row('Sanctions list', d.sanctions_checked ? 'checked; a match is shown beside the address' : 'not checked') + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- lending
  function lendingHtml(d) {
    const l = d.liquidations, usd = v => v == null ? 'not given' : '$' + e(v);
    return (d.not_read.length ? `<div class="notice">Not read, so unknown: ${d.not_read.map(x => `${e(x.market)} (${e(x.reason)})`).join('; ')}</div>` : '') +
      (d.positions.length ? d.positions.map(p => `<h3>${e(p.market)} ${badge(p.state, p.state === 'can be liquidated' || p.state === 'unknown')}</h3>` + (p.collateral_usd == null ? '' : row('Collateral and debt', `${usd(p.collateral_usd)} and ${usd(p.debt_usd)}`) + row('Health', p.health == null ? 'no debt' : e(p.health)) + row('Liquidation starts when debt reaches', `${e(p.liquidation_threshold_percent)}% of the collateral`)) +
        table(['Asset', 'Supplied', 'Borrowed', 'Used as collateral'], p.assets.map(a => [`${e(a.symbol || 'unnamed token')}<br>${who(d.network, a.address)}`, e(a.supplied ?? 'unknown'), a.borrowed == null ? (a.is_borrowed ? 'unknown' : '0') : e(a.borrowed), a.used_as_collateral ? 'yes' : 'no'])) + (p.assets_omitted ? `<p class="hint">${e(p.assets_omitted)} more assets are not shown.</p>` : '')).join('') :
        `<p><b>No position in the ${e(d.markets_read)} market(s) that were read.</b></p>`) +
      '<h3>Liquidations of this wallet</h3>' + (!l || l.from_block == null ? '<p class="hint">Not read, so unknown.</p>' : (l.events.length ? table(['Market', 'Debt repaid', 'Collateral taken', 'By', 'Transaction'], l.events.map(x => [e(x.market), x.debt_repaid == null ? 'not given' : `${e(x.debt_repaid)} ${e(x.debt_asset)}`, x.collateral_taken == null ? 'not given' : `${e(x.collateral_taken)} ${e(x.collateral_asset)}`, who(d.network, x.by), `block ${e(x.block)}<br>${tx(d.network, x.tx_hash)}`])) : '<p class="hint">None in the blocks that were read.</p>') +
        `<p class="hint">Blocks ${e(l.from_block)} to ${e(l.to_block)}. Older blocks are unknown.${l.problem ? ' Reading stopped: ' + e(l.problem) : ''}</p>`) +
      row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) + row('Markets', e(d.markets.join('; '))) + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- real-world assets
  // ---------------------------------------------------------------- S5.10: a lending market, and orders that others filled
  function marketHtml(d) {
    const cut = v => { const t = String(v).replace(/(\.\d{4})\d+$/, '$1'); return Number(t) === 0 && Number(v) > 0 ? 'less than 0.0001' : t; };
    const pct = v => v == null ? 'unknown' : e(cut(v)) + '%', sure = (s, v) => v == null ? 'unknown' : (s.at_least ? 'at least ' : '') + pct(v);
    const side = (title, s) => `<h4>${title}</h4>` + row('Total', s.total == null ? 'unknown' : `${e(s.total)} ${e(d.symbol || '')}`) + row('Largest, five largest, ten largest', `${sure(s, s.top1_percent)}, ${sure(s, s.top5_percent)}, ${sure(s, s.top10_percent)}`) +
      row('Based on', `${e(s.basis)}${s.accounts.length ? `, ${e(s.read)} account(s) asked${s.unread ? `, ${e(s.unread)} not read` : ''}` : ''}${s.from_block == null ? '' : `, from block ${e(s.from_block)}`}`) +
      (s.accounts.length ? `<details><summary style="min-height:24px">The largest accounts that were found</summary>${table(['Account', 'Amount', 'Share'], s.accounts.map(a => [who(d.network, a.address) + (a.labels.length ? `<br><small class="hint">${e(a.labels.join(', '))}</small>` : '') + (a.service ? ' ' + badge('known service') : ''), a.amount == null ? 'unknown' : e(a.amount), pct(a.percent)]))}</details>` : '');
    return (d.not_read.length ? `<div class="notice">Not read, so unknown: ${d.not_read.map(x => `${e(x.market)} (${e(x.reason)})`).join('; ')}</div>` : '') + `<p><b>${e(d.symbol || 'unnamed token')}</b> ${who(d.network, d.asset)}</p>` +
      (d.markets.length ? d.markets.map(m => `<h3>${e(m.market)} ${m.state.map(s => badge(s, true)).join(' ')}</h3>` + row('Pays suppliers now', `${pct(m.supply_rate_percent)} a year`) + row('Charges borrowers now', `${pct(m.borrow_rate_percent)} a year`) + row('Lent out', pct(m.used_percent)) + side('Suppliers', m.suppliers) + side('Borrowers', m.borrowers)).join('') :
        `<p>None of the ${e(d.markets_read)} market(s) that were read lends this token.</p>`) + row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) + hints(d.notes) + foot(d);
  }

  function ordersHtml(d) {
    const sum = p => `${e(p.amount ?? (p.raw == null ? 'unknown amount of' : p.raw + ' raw units of'))} ${e(p.symbol || p.token)}`, known = a => (d.labels[a] || []).length ? `<br><small class="hint">${e(d.labels[a].join(', '))}</small>` : '';
    return row('Transaction', `${e(d.status)}, block ${e(d.block)}, ${when(d.block_time)}`) + (d.orders.length ? d.orders.map((o, i) => `<h3>${i + 1}. ${e(o.protocol)} ${o.recognised ? '' : badge('unverified contract', true)}</h3>` + (o.recognised ? '' : `<p class="hint">The event came from ${who(d.network, o.contract)}, which is not on AMLPro's list. Any contract can write such an event.</p>`) +
      row('User', who(o.sell_network, o.user) + known(o.user)) + row('Filled by', o.filler ? who(o.buy_network, o.filler) + known(o.filler) : 'unknown') +
      row('Asked', o.asked ? `${o.asked.sell ? `give ${e(o.asked.sell.means)} ${sum(o.asked.sell)}` : 'what to give is not stated for this network'}; get ${o.asked.buy.map(b => `${e(b.means)} ${sum(b)}${b.receiver ? ` at ${who(o.buy_network, b.receiver)}` : ''}`).join(' and ')}; until ${/^\d{4}-/.test(o.asked.deadline) ? when(o.asked.deadline) : e(o.asked.deadline)}` + (o.asked.part ? '. Only a part was carried out here' : '') : 'not known') +
      row('Gave', o.left ? `${sum(o.left)} (${e(o.left.state)})` : 'not known') +
      row('Arrived', o.arrived.length ? o.arrived.map(a => `${sum(a)} ${badge(a.state, a.state === 'less than asked' || a.state === 'unknown')}${a.note ? ` <small class="hint">${e(a.note)}</small>` : ''}`).join('<br>') : 'not known') +
      (o.sell_network === o.buy_network ? '' : row('Networks', `${e(o.sell_network)} to ${e(o.buy_network || 'unknown')}${o.fill_tx ? `, filled in ${tx(o.buy_network, o.fill_tx)}` : ''}`)) + (o.why ? `<p class="hint">${e(o.why)}</p>` : '')).join('') +
      (d.orders_total > d.orders.length ? `<p class="hint">The first ${e(d.orders.length)} of ${e(d.orders_total)} orders.</p>` : '') : '<p>No filled order of UniswapX, CoW Protocol or Across is in this transaction.</p>') + hints(d.notes) + foot(d);
  }

  function assetsHtml(d) {
    const powers = c => !c ? 'not read, so unknown' : c.state !== 'read' ? `unknown: ${e(c.reason)}` : (Object.entries(c.powers).map(([k, v]) => `<b>${e(d.powers[k] || k)}</b> <small class="hint">${e(v.join(', '))}</small>`).join('<br>') || 'none of the known functions') + (c.upgradable ? '<br><b>Behind a proxy: the code can be replaced</b>' : '');
    return table(['Token', 'Stands for', 'Supply', 'Issuer controls in the code', 'Transfers', ...(d.wallet ? ['This wallet'] : [])], d.assets.map(a => [`<b>${e(a.symbol)}</b>, ${e(a.issuer)}<br>${who(d.network, a.address)}${a.not_read.length ? `<br><small class="hint">not read: ${e(a.not_read.join(', '))}</small>` : ''}`, e(a.stands_for), e(a.supply ?? 'unknown'), powers(a.controls),
      a.paused == null ? 'the contract does not say' : a.paused ? badge('paused now', true) : 'not paused', ...(d.wallet ? [`holds ${e(a.held ?? 'an unknown amount')}${a.holder_status ? `<br>${a.holder_status.answer ? '' : 'not '}${e(a.holder_status.question)}` : ''}`] : [])])) + row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) + hints(d.notes) + foot(d);
  }

  const none2 = () => '', hashField = (id, label) => field(id, label, 'Transaction hash (0x…)', true).replace('maxlength="42"', 'maxlength="66"'), badHash = 'Enter a transaction hash: 0x followed by 64 hexadecimal characters.';
  // ---------------------------------------------------------------- several transactions of one incident
  function incidentHtml(d) {
    const net = d.network, sum = xs => xs.map(x => `${e(x.amount)} ${e(x.symbol || x.asset || '')}`).join('<br>');
    const tag = a => { const l = (d.labels[a] || [])[0]; return who(net, a) + (l ? `<br><small class="hint">${e(l.label)} (${e(l.source)})</small>` : ''); };
    const shared = xs => xs.length ? table(['Address', 'What it did'], xs.map(s => [tag(s.address) + (s.service ? ' ' + badge('known service') : '') + (s.sanctioned ? ' ' + badge('on the sanctions list', true) : ''), s.in.map(x => `<b>${e(x.number)}</b>: ${e(x.roles.join(', '))}`).join('<br>')])) : none;
    return (d.not_read.length ? `<div class="notice"><b>Not read, so missing below</b>${plain(d.not_read.map(x => `${tx(net, x.tx_hash)} <code>${e(x.tx_hash)}</code>: ${e(x.reason)}`))}</div>` : '') +
      `<h3>${e(d.transactions.length)} of ${e(d.asked)} transactions in order</h3>` + table(['#', 'When', 'Transaction', 'Sender', 'What happened', 'Had more afterwards'], d.transactions.map(t => [e(t.number), `${when(t.time)}<br><small class="hint">block ${e(t.block)}${t.seconds_after_first ? `, ${span(t.seconds_after_first)} after the first` : ''}</small>`,
        tx(net, t.tx_hash) + (t.documented ? `<br><small class="hint">named in a public analysis: ${e(t.documented.incident)}</small>` : ''), tag(t.sender), `${e(t.status)}; ${e(t.moves)} value move(s), ${e(t.flash_loans)} flash loan(s), ${e(t.contracts_made)} contract(s) made${t.gaps.length ? `<br><small class="hint">Missing: ${e(t.gaps.join(' '))}</small>` : ''}`,
        t.gained.map(g => `${who(net, g.address)}<br>${sum(g.received)}`).join('<br>') || 'not known'])) +
      '<h3>Addresses in more than one of them</h3>' + shared(d.shared.filter(s => !s.only_called)) + '<h3>Contracts that several of them called</h3>' + shared(d.shared.filter(s => s.only_called)) +
      (d.shared_total > d.shared.length ? `<p class="hint">The first ${e(d.shared.length)} of ${e(d.shared_total)}.</p>` : '') +
      `<h3>Who had more after all of them</h3>${d.sums_complete ? '' : '<p class="hint">Not complete: transactions, moves or amounts are missing, so these sums can be wrong.</p>'}` + (d.gained.length ? table(['Address', 'More of'], d.gained.map(g => [tag(g.address), sum(g.received)])) : none) +
      (d.gained_total > d.gained.length ? `<p class="hint">The first ${e(d.gained.length)} of ${e(d.gained_total)}.</p>` : '') + row('Sanctions list', d.sanctions_checked ? 'checked; a match is shown beside the address' : 'not checked') + hints(d.notes) + foot(d);
  }

  Object.assign(CARDS, {
    investigate: {page: 'wallet', all: true, title: 'Investigate this wallet in one run', text: 'First funding, sources and uses, main paths, bridge transfers, risk evidence and what is missing. One search, fixed limits', go: 'Start', wait: 'Reading the wallet and the wallets around it. This can take two minutes…', html: investigateHtml, click: saveInvestigation,
      valid: WALLET, invalid: 'Enter a wallet address.', fields: field('investigateAddress', 'Wallet address', 'Wallet address', true).replace('maxlength="42"', 'maxlength="130"'), query: none2, request: (network, address) => post('/api/v1/intel/investigate', {network, address})},
    compare: {page: 'wallet', all: true, title: 'Compare wallets side by side', text: 'What two to five wallets share: counterparties, first funders, services and dates, with a stated confidence', go: 'Compare', wait: 'Reading the histories…', html: compareHtml,
      valid: /^\s*[^\s<>"']{2,130}([\s,;]+[^\s<>"']{2,130}){1,4}\s*$/, invalid: 'Enter two to five wallet addresses, one per line or with commas between them.',
      fields: '<textarea class="field" id="compareAddress" aria-label="Wallet addresses, two to five" placeholder="Two to five wallet addresses, one per line" rows="3" maxlength="700" required style="flex:1 1 320px;min-width:0"></textarea>', query: none2,
      request: (network, text) => post('/api/v1/intel/wallet-compare', {network, addresses: text.split(/[\s,;]+/).filter(Boolean)})},
    'historical-balance': {title: 'Balance on a past day', text: 'What an address held at the end of a day or at a block: own coin, USDC, USDT and one token you name', go: 'Read balance', wait: 'Finding the block and asking nodes that keep old states…', html: historyHtml, url: (net, a) => `/api/v1/intel/historical-balance/${encodeURIComponent(net)}/${encodeURIComponent(a)}`,
      fields: field('historical-balanceAddress', 'Wallet address', 'Wallet address (0x…)', true) + '<input class="field" id="historyDay" type="date" aria-label="Day (UTC)"><input class="field" id="historyBlock" aria-label="Block number instead of a day" placeholder="or block number" inputmode="numeric" maxlength="15">' + field('historyToken', 'Token address, optional', 'Token (optional)'),
      query() {
        const day = $('historyDay').value, block = $('historyBlock').value.trim(), token = $('historyToken').value.trim();
        if (!day === !block) throw Error('Choose a day or enter a block, not both.');
        if (block && !/^[1-9][0-9]*$/.test(block)) throw Error('Enter the block as a whole number.');
        if (token && !ADDRESS.test(token)) throw Error('Enter the token as 0x followed by 40 hexadecimal characters, or leave it empty.');
        return '?' + (day ? 'day=' + encodeURIComponent(day) : 'block=' + encodeURIComponent(block)) + (token ? '&token=' + encodeURIComponent(token) : '');
      }},
    reconstruction: {title: 'One transaction in order', text: 'Value moves step by step, flash loans, new contracts and the sender\'s funding. Facts only, no verdict', go: 'Read transaction', wait: 'Reading the calls, events and past states. This can take a minute…', html: reconstructionHtml, valid: HASH, invalid: badHash,
      fields: hashField('reconstructionAddress', 'Transaction hash'), query: none2, url: (net, h) => `/api/v1/intel/reconstruction/${encodeURIComponent(net)}/${encodeURIComponent(h)}`},
    incident: {title: 'Several transactions of one incident', text: 'Two to ten transactions that you enter, in order, with the addresses they share and who had more afterwards', go: 'Read them', wait: 'Reading every transaction. This can take two and a half minutes…', html: incidentHtml, query: none2,
      valid: /^\s*0x[0-9a-fA-F]{64}([\s,;]+0x[0-9a-fA-F]{64}){1,9}[\s,;]*$/, invalid: 'Enter two to ten transaction hashes of one network, one per line.',
      fields: '<textarea class="field" id="incidentAddress" aria-label="Transaction hashes, two to ten" placeholder="Two to ten transaction hashes (0x…), one per line" rows="4" maxlength="900" required style="flex:1 1 320px;min-width:0"></textarea>',
      request: (network, text) => post('/api/v1/intel/incident-timeline', {network, tx_hashes: text.split(/[\s,;]+/).filter(Boolean)})},
    'execution-evidence': {title: 'Execution evidence of a transaction', text: 'Receipt, block, balance changes, calls and state changes in one file with a SHA-256', go: 'Check what can be read', wait: 'Reading the transaction…', html: evidenceHtml, click: evidenceFile, valid: HASH, invalid: badHash,
      fields: hashField('execution-evidenceAddress', 'Transaction hash'), query: none2, url: (net, h) => `/api/v1/intel/execution-evidence/${encodeURIComponent(net)}/${encodeURIComponent(h)}`},
    lending: {title: 'Lending positions', text: 'Collateral, debt, health and recent liquidations of a wallet in Aave V3 and Compound V3', go: 'Read positions', wait: 'Reading the markets…', html: lendingHtml, fields: field('lendingAddress', 'Wallet address', 'Wallet address (0x…)', true), query: none2},
    'lending-market': {title: 'Lending market of one token', text: 'Rate now with its block, how much is lent out, and the share of the largest suppliers and borrowers in Aave V3 and Compound V3', go: 'Read market', wait: 'Reading the markets and their largest accounts…', html: marketHtml, query: none2,
      fields: field('lending-marketAddress', 'Token address', 'Token address (0x…)', true)},
    'order-fill': {title: 'Order filled by somebody else', text: 'UniswapX, CoW Protocol, Across and standard ERC-7683 orders: who filled the order, what it asked and what arrived, as far as the receipt proves it', go: 'Read order', wait: 'Reading the transaction…', html: ordersHtml, valid: HASH, invalid: badHash,
      fields: hashField('order-fillAddress', 'Transaction hash'), query: none2, url: (net, h) => `/api/v1/intel/order-fill/${encodeURIComponent(net)}/${encodeURIComponent(h)}`},
    'real-world-assets': {title: 'Tokens of real-world assets', text: 'Known tokens for funds, treasury bills and gold on Ethereum, and what their issuer can do: pause, freeze, approve holders', go: 'Read tokens', wait: 'Reading the contracts…', html: assetsHtml, valid: /^(0x[0-9a-fA-F]{40})?$/, invalid: 'Enter the wallet as 0x followed by 40 hexadecimal characters, or leave it empty.',
      fields: field('real-world-assetsAddress', 'Wallet address, optional', 'Wallet address (optional)'), query: none2, url: (net, a) => `/api/v1/intel/defi/${encodeURIComponent(net)}/real-world-assets${a ? '?wallet=' + encodeURIComponent(a) : ''}`}});
  globalThis.investigationCardsUi = {investigateHtml, saveInvestigation, compareHtml, historyHtml, evidenceHtml, reconstructionHtml, incidentHtml, lendingHtml, marketHtml, ordersHtml, assetsHtml};
})();
