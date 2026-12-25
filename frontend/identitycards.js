// AMLPro S4.11, S7.15.06: what a token is and whether it looks like a known asset, and facts that fit person-to-person trading. Cards of protocolchecks.js.
'use strict';
(function () {
  const {CARDS, kit: {e, who, row, hints, table, when, foot, labels, field}} = protocolChecksUi;
  const badge = (text, warn) => `<span class="badge${warn ? ' b-warn' : ''}">${e(text)}</span>`, list = xs => '<ul>' + xs.map(x => `<li style="overflow-wrap:anywhere">${x}</li>`).join('') + '</ul>', nothing = () => '';

  function tokenHtml(d) {
    const m = d.maker, k = d.recognised, c = d.created;
    return `<p>${who(d.network, d.address)}</p>` + row('Calls itself', `${e(d.name || 'no name')} (${e(d.symbol || 'no symbol')})`) + row('Kind', e(d.standard)) +
      row('Known by its address', k ? `${badge('yes')} ${e(k.symbol)}, ${e(k.by)} (${e(k.list)})` : `${badge('no', true)} This address is not on AMLPro's short lists. Most genuine tokens are not on them either.`) +
      row('Contract made', c.block ? `block ${e(c.block)}, ${when(c.time)}${c.days == null ? '' : ` (${e(c.days)} days ago)`}` : 'unknown') +
      row('Made by', m ? `${who(d.network, m.address)} ${e(m.how)}${m.transactions_before == null ? '' : `; it had sent ${e(m.transactions_before)} transaction(s) before`}. ${e(labels(m.facts) || 'No label in AMLPro')}. Sanctions list: ${e(d.sanctions_checked && m.facts ? m.facts.sanctions || 'not listed' : 'not checked')}` : 'unknown') +
      '<h3>Signs of a copy</h3>' + (k ? '<p>Not looked for: the address itself is recognised.</p>' : d.signs.length ? list(d.signs.map(s => `${e(s.sign)}<br><small class="hint">Ordinary explanation: ${e(s.ordinary)}</small>`)) : '<p>None of the signs that were looked for. That does not show that the token is genuine.</p>') +
      (d.not_read.length ? `<div class="notice"><b>Not read, so unknown:</b> ${e(d.not_read.join('; '))}</div>` : '') + hints(d.notes) + foot(d);
  }

  function p2pHtml(d) {
    const says = f => f.fits == null ? badge('unknown', true) : badge(f.fits ? 'fits' : 'does not fit');
    return `<p>${who(d.network, d.address)}</p><div class="notice"><b>${e(d.statement)}</b></div>` + (d.own_service.length ? `<p>${badge('known service', true)} AMLPro has this wallet as ${e(d.own_service.join(', '))}, which explains such a picture by itself.</p>` : '') +
      (d.facts.length ? table(['Fact', 'Measured', 'Limit', 'Result'], d.facts.map(f => [e(f.fact), e(f.value), e(f.limit), says(f)])) : '') +
      row('Counted', `${e(d.stablecoin_transfers)} USDT and USDC transfers, ${when(d.first)} to ${when(d.last)}; ${e(d.with_services)} with known services are left out of the first three facts`) +
      row('History', d.whole_history ? 'read whole' : `${badge('newest part only', true)} ${e(d.history_problem || 'Older transfers were not read and may change the picture.')}`) +
      '<h3>What else explains the same picture</h3>' + list(d.also_explained_by.map(e)) + hints(d.notes) + foot(d);
  }

  Object.assign(CARDS, {
    'token-identity': {title: 'Who made this token', text: 'Maker and age of a token or NFT collection, and signs that it copies a known asset. Signs only, no verdict', go: 'Check token', wait: 'Finding the block in which the contract was made. This can take a minute…', html: tokenHtml, query: nothing,
      fields: field('token-identityAddress', 'Token or collection contract address', 'Contract address (0x…)', true), url: (net, a) => `/api/v1/intel/token-identity/${encodeURIComponent(net)}/${encodeURIComponent(a)}`},
    'p2p-indicators': {page: 'wallet', all: true, title: 'Person-to-person trading: facts that fit', text: 'Counts four facts over USDT and USDC transfers. Not calibrated, and no statement about a person', go: 'Count', wait: 'Reading the history…', html: p2pHtml, query: nothing, valid: /^[^\s<>"']{2,130}$/, invalid: 'Enter a wallet address.',
      fields: field('p2p-indicatorsAddress', 'Wallet address', 'Wallet address', true).replace('maxlength="42"', 'maxlength="130"'), url: (net, a) => `/api/v1/intel/p2p-indicators/${encodeURIComponent(net)}/${encodeURIComponent(a)}`}});
  globalThis.identityCardsUi = {tokenHtml, p2pHtml};
})();
