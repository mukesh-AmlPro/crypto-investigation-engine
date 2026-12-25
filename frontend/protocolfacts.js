// AMLPro S5.11.03, S5.11.04, S5.8.02, S5.8.04, S5.10.02, S5.10.03: bridge reserves, stated rules, protocol overview, staking and vesting cards beside protocolchecks.js.
'use strict';
(function () {
  const {CARDS, kit: {e, who, row, hints, table, when, foot, labels, span, field}} = protocolChecksUi;
  const ADDRESS = /^0x[0-9a-fA-F]{40}$/;
  const amount = (v, unit) => v == null ? 'unknown' : `${e(v)} ${e(unit || 'unnamed token')}`;
  const badge = (text, warn) => `<span class="badge${warn ? ' b-warn' : ''}">${e(text)}</span>`;
  const optional = (id, label) => { const v = $(id).value.trim(); if (v && !ADDRESS.test(v)) throw Error(`Enter ${label} as 0x followed by 40 hexadecimal characters, or leave it empty.`); return v; };

  // ---------------------------------------------------------------- bridge reserves
  function bridgeHtml(d) {
    const t = d.token, r = d.ethereum_token, head = {NOT_COMPARED: `<div class="notice"><b>Not compared.</b> ${e(d.reason)}</div>`,
      LOCKED_COVERS_MINTED: '<p><b>At these two moments at least as much was locked as was minted.</b></p>',
      MORE_MINTED: `<p>${badge('Check', true)} <b>At these two moments more was minted than was locked.</b> The numbers do not show the cause.</p>`}[d.state] || '<div class="notice">Unknown result.</div>';
    return head + table(['What', 'Amount', 'Read at'], [
      ['Minted on the other network', amount(d.minted, t.symbol), `${e(d.minted_at.network)}, block ${e(d.minted_at.block)}, ${when(d.minted_at.time)}`],
      ['Locked on Ethereum', amount(d.locked, (r || {}).symbol), `block ${e(d.locked_at.block)}, ${when(d.locked_at.time)}`],
      ['Locked less minted', d.difference == null ? 'not given' : `${amount(d.difference, t.symbol)}${d.difference_percent == null ? '' : ` (${e(d.difference_percent)}%)`}`, `${span(d.seconds_apart)} between the two moments`]]) +
      row('Token', who(d.network, t.address)) + row('Token on Ethereum', r ? who('ethereum', r.address) : 'not known') + row('Lock contract', d.lock ? who('ethereum', d.lock) : 'not known') +
      (d.lock_read_from ? row('Locked amount from', e(d.lock_read_from)) : '') + (d.confirmed.length ? row('Confirmed on the chain', e(d.confirmed.join('; '))) : '') + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- stated rules
  const rulesTable = rules => table(['Rule', 'Values', 'Result'], rules.map(r => [`${e(r.rule)}<br><small class="hint">${e(r.form)}${r.note ? '. ' + e(r.note) : ''}</small>`,
    r.values.map(v => `${e(v.name)}: ${amount(v.amount, v.unit)}`).join('<br>'), badge(r.result, r.result !== 'holds')]));
  function invariantsHtml(d) {
    return (d.rules.length ? rulesTable(d.rules) : `<div class="notice"><b>No rule was checked.</b> ${d.forms_not_read.length ? 'The contract could not be read completely.' : 'No stated rule fits this contract. That says nothing about whether it is in order.'}</div>`) +
      row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) + row('Contract', who(d.network, d.address)) + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- protocol overview
  const RELATION = {itself: 'the contract itself', control: 'controls', 'price source': 'gives a price to', token: 'is a token of', contract: 'is used by', code: 'is the code of'};
  const roles = xs => xs.map(r => `${e(RELATION[r.relation] || r.relation)}${r.of ? ' ' + e(r.of_name || r.of) : ''}`).join('<br>');
  const kind = n => `${e(n.type)}${n.detail ? ', ' + e(n.detail) : ''}`;
  function sideHtml(net, p) {
    const c = p.changes, feeds = p.feeds || [];
    return `<h3>${e(p.detail || 'Contract')} ${who(net, p.address)}</h3>` + row('What it is', kind(p) + (p.proxy ? `; ${e(p.proxy)}` : '')) + row('Labels', e(labels(p) || 'none in AMLPro')) +
      '<h4>Who controls it</h4>' + (p.controls.length ? table(['Address', 'What that is', 'Read from'], p.controls.map(x => [who(net, x.address), kind(x), e(x.how.join(', '))])) : '<p class="hint">Not found, so unknown.</p>') +
      '<h4>Recent owner, upgrade, pause and role events</h4>' + (!c ? '<p class="hint">Not read, so unknown.</p>' : c.events.length ? table(['Event', 'Block', 'Transaction'], c.events.map(x => [e(x.event), e(x.block), txLink(net, x.tx_hash)])) +
        (c.omitted ? `<p class="hint">${e(c.omitted)} older ones are not shown.</p>` : '') : `<p class="hint">None in blocks ${e(c.from_block)} to ${e(c.to_block)}. Older blocks were not read.</p>`) +
      '<h4>Price feeds</h4>' + (feeds.length ? table(['Feed', 'Price', 'Age'], feeds.map(f => [`${e(f.description || 'unnamed feed')}<br>${who(net, f.address)}`, e(f.price ?? 'unknown'),
        `${span(f.age_seconds)}${f.older_than_usual ? ' ' + badge('older than usual', true) : f.older_than_usual == null ? '<br><small class="hint">whether that is usual is unknown</small>' : ''}`])) : `<p class="hint">${p.feeds ? 'None found.' : 'Not read, so unknown.'}</p>`) +
      '<h4>Stated rules</h4>' + ((p.rules || []).length ? rulesTable(p.rules) : '<p class="hint">None checked.</p>') +
      '<h4>Labels and sanctions that need a look</h4>' + (p.warnings.length ? table(['Address', 'Role', 'Why'], p.warnings.map(w => [who(net, w.address), roles(w.roles), badge('Check', true) + ' ' + e(w.reasons.join('; '))])) :
        `<p class="hint">None among the ${e(p.addresses_found)} addresses found${p.sanctions_checked ? '' : '; the sanctions list was not checked'}.</p>`) +
      '<h4>Reviewed incident reports</h4>' + (p.incidents.length ? table(['Address', 'Role', 'Report'], p.incidents.map(i => [who(net, i.address), roles(i.roles), `${e(i.scam_type)}, reviewed ${when(i.reviewed_at)}`])) : '<p class="hint">None recorded in AMLPro for these addresses.</p>') +
      '<h4>What is missing</h4><ul>' + p.gaps.map(g => `<li>${e(g)}</li>`).join('') + '</ul>';
  }
  function protocolHtml(d) {
    return (d.shared ? '<h3>What both depend on</h3>' + (d.shared.length ? table(['Address', 'What that is', 'For the first', 'For the second'], d.shared.map(s => [who(d.network, s.address) + (s.warning.length ? `<br>${badge('Check', true)} ${e(s.warning.join('; '))}` : ''),
      kind(s), ...s.roles.map(roles)])) : '<p class="hint">Nothing shared was found in what was read. That does not show that nothing is shared.</p>') : '') + d.protocols.map(p => sideHtml(d.network, p)).join('') + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- staking
  function stakingHtml(d) {
    const g = d.eigenlayer;
    return (d.holdings.length ? table(['Token', 'Held', 'Stands for', 'Rate and where it comes from'], d.holdings.map(h => [`<b>${e(h.symbol)}</b>, ${e(h.protocol)}<br><small class="hint">${e(h.kind)}</small><br>${who(d.network, h.address)}`, e(h.amount),
      amount(h.represents, h.unit), h.rate == null ? e(h.note || 'unknown') : `1 ${e(h.symbol)} = ${e(h.rate)} ${e(h.unit)}<br><small class="hint">${e(h.rate_source)}</small>`])) :
      `<p><b>None of the ${e(d.looked_for.length - d.not_read.length)} tokens that were read is held here.</b> Other staking positions are not looked for.</p>`) +
      '<h3>EigenLayer (restaking)</h3>' + (!g ? '<p class="hint">Not read, so unknown.</p>' : (g.deposits.length ? table(['Deposit', 'Amount', 'Strategy'], g.deposits.map(x => [e((x.token || {}).symbol || 'unnamed token'),
        x.amount == null ? `unknown (${e(x.shares)} shares)` : e(x.amount), who(d.network, x.strategy)])) : '<p class="hint">No token deposits.</p>') + (g.omitted ? `<p class="hint">${e(g.omitted)} more deposits are not shown.</p>` : '') +
        row('ETH from own validators', g.native_eth == null ? 'unknown' : `${e(g.native_eth)} ETH`) + row('Delegated to operator', g.operator ? who(d.network, g.operator) : 'nobody, or not read') + `<p class="hint">${e(g.note)}</p>`) +
      row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) + row('Looked for', e(d.looked_for.map(t => t.symbol).join(', '))) + hints(d.notes) + foot(d);
  }

  // ---------------------------------------------------------------- vesting
  function vestingHtml(d) {
    const a = d.amounts, u = d.token.symbol;
    return `<p><b>${amount(a.locked, u)} still locked</b> of ${amount(a.total, u)}.</p>` + table(['Part', 'Amount'], [['Total', amount(a.total, u)], ['Vested by now', amount(a.vested, u)], ['Already released', amount(a.released, u)],
      ['Vested, not yet released', amount(a.ready, u)], ['Still locked', amount(a.locked, u)], ...('returned' in a ? [['Returned to the sender', amount(a.returned, u)]] : [])]) +
      row('Form', e(d.form) + (d.stream ? `, stream ${e(d.stream)}` : '')) + row('Status', e(d.status)) + row('Start', when(d.start)) + row('Cliff', d.cliff ? when(d.cliff) : 'none given') + row('End', when(d.end)) +
      row('Recipient', who(d.network, d.recipient)) + (d.sender ? row('Sender', who(d.network, d.sender)) : '') + (d.cancelable == null ? '' : row('Can be cancelled', d.cancelable ? 'yes' : 'no')) +
      row('Token', d.token.address ? who(d.network, d.token.address) : e(u)) + (d.later.length ? '<h3>Vested later, as the contract says today</h3>' + table(['Date', 'Vested by then'], d.later.map(x => [when(x.time), amount(x.vested, u)])) : '') +
      row('Read at', `block ${e(d.block)} (${when(d.block_time)})`) + hints(d.notes) + foot(d);
  }

  const none = () => '';
  Object.assign(CARDS, {
    'bridge-reserves': {title: 'Bridge reserves', text: 'For a bridged token on OP Mainnet, Arbitrum One or Polygon: what the bridge holds on Ethereum against what was minted', go: 'Compare', wait: 'Reading both networks…', html: bridgeHtml,
      fields: field('bridge-reservesAddress', 'Bridged token address', 'Token address on the other network (0x…)', true), query: none},
    invariants: {title: 'Stated rules', text: 'Checks a few rules that a vault, pair, wrapped coin or lending market must keep, with the values at one block', go: 'Check rules', wait: 'Reading the contract…', html: invariantsHtml,
      fields: field('invariantsAddress', 'Contract address', 'Contract address (0x…)', true), query: none},
    protocol: {title: 'Protocol overview', text: 'Control, recent changes, price feeds, rules, sanctions and incident reports of one protocol, and what it shares with a second one. No score', go: 'Read overview', wait: 'Reading the protocol. This can take one to two minutes…', html: protocolHtml,
      fields: field('protocolAddress', 'Protocol contract address', 'Protocol contract (0x…)', true) + field('protocolOther', 'Second protocol contract address, optional', 'Second protocol (optional)'),
      query() { const o = optional('protocolOther', 'the second protocol'); return o ? '?other=' + encodeURIComponent(o) : ''; }},
    staking: {title: 'Staking and restaking tokens held', text: 'Recognised liquid-staking and restaking tokens of one Ethereum address, and what they stand for according to their contracts', go: 'Read holdings', wait: 'Reading the balances…', html: stakingHtml,
      fields: field('stakingAddress', 'Wallet address', 'Wallet address (0x…)', true), query: none},
    vesting: {title: 'Token vesting', text: 'Schedule, released and still locked amount of an OpenZeppelin VestingWallet or a Sablier stream', go: 'Read schedule', wait: 'Reading the schedule…', html: vestingHtml,
      fields: field('vestingAddress', 'Vesting contract address', 'Vesting contract (0x…)', true) + field('vestingToken', 'Token address, optional', 'Token (for a VestingWallet; empty: the coin)') +
        '<input class="field" id="vestingStream" aria-label="Sablier stream number, optional" placeholder="Stream number (Sablier)" inputmode="numeric" maxlength="15">',
      query() {
        const t = optional('vestingToken', 'the token'), n = $('vestingStream').value.trim();
        if (n && !/^[1-9][0-9]*$/.test(n)) throw Error('Enter the stream as a whole number, or leave it empty.');
        const q = [t && 'token=' + encodeURIComponent(t), n && 'stream=' + encodeURIComponent(n)].filter(Boolean);
        return q.length ? '?' + q.join('&') : '';
      }}});
  if (globalThis.contractCompareText) CARDS['contract-compare'] = {title: 'Compare two contracts', text: 'How far the deployed code of two contracts is the same. The same code does not mean the same owner', go: 'Compare code', wait: 'Reading both contracts…',
    url: (net, address) => `/api/v1/intel/contract/${encodeURIComponent(net)}/${encodeURIComponent(address)}`, html: d => `<pre style="white-space:pre-wrap;overflow-wrap:anywhere;margin:0">${e(contractCompareText(d))}</pre>`,
    fields: field('contract-compareAddress', 'First contract address', 'First contract (0x…)', true) + field('contract-compareOther', 'Second contract address', 'Second contract on the same network (0x…)', true),
    query() { const o = optional('contract-compareOther', 'the second contract'); if (!o) throw Error('Enter a second contract address.'); return '?section=compare&other=' + encodeURIComponent(o); }};
  globalThis.protocolFactsUi = {bridgeHtml, invariantsHtml, protocolHtml, stakingHtml, vestingHtml};
})();
