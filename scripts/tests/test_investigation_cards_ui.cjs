// S3.13, S3.14, S4.14, S5.9, S5.10, S5.10.01: the cards of investigationcards.js. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const elements = {}, $ = id => elements[id] = elements[id] || {value: '', innerHTML: '', textContent: ''}, asked = [], evil = '<img src=x onerror=alert(1)>';
let answer = () => { throw Error(evil); };
const context = createContext({escapeHtml, $, document: {addEventListener() {}, querySelectorAll: () => []}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`,
  txLink: (net, h) => `<button data-tx="${escapeHtml(h)}">tx</button>`, api: async (url, options) => { asked.push([url, options && JSON.parse(options.body)]); return answer(url); }});
runInContext(read('protocolchecks.js'), context);
runInContext(read('investigationcards.js'), context);
const ui = context.investigationCardsUi, {run, CARDS} = context.protocolChecksUi, A = '0x' + 'a'.repeat(40), H = '0x' + 'c'.repeat(64);
const safe = html => { assert.doesNotMatch(html, /<img/); assert.doesNotMatch(html, /undefined|NaN|\[object/); return html; };
const label = [{label: evil, classification: 'c', source: 's'}], end = {notes: [evil], source: evil, retrieved_at: 'now', block: 1, block_time: null, network: 'ethereum'};

// ---- one run
const pathRow = {path: [A, A, A], amounts: [{at_most: '3', asset: evil}], legs: [{from: A, to: A, transfers: [{amount: '3', asset: evil, timestamp: null, tx_hash: evil}]}], time_order_unverified: true};
const part = (state, extra) => ({state, reason: state === 'read' ? null : evil, ...extra}), side = [{address: A, transfers: 1, assets: [{asset: evil, amount: '1'}], labels: label, sanctions: null}];
const one = {network: 'bitcoin', address: evil, generated_at: 'now', bounds: {hops: 2, wallets: 10, seconds: 150}, gaps: [evil], limits: [evil], graph: {nodes: [1]}, parts: {funding: part('read', {first_funder: {address: A, amount: '1', asset: evil, timestamp: null, tx_hash: evil, scope: evil, labels: label}}),
  sources_and_uses: part('partly read', {sources: side, uses: [], sources_total: 9, uses_total: 0}), paths: part('read', {out: {paths: [pathRow], found: 4}, in: {paths: [], found: 0}}), bridges: part('read', {transfers: [{bridge: evil, direction: 'into the bridge', amount: '1', asset: evil, timestamp: null, tx_hash: evil}], total: 1}),
  risk: part('partly read', {band: null, factors: [{explanation: evil}], sanctions: 'not checked', labels: label, flagged_sources: [{address: A, sanctions: evil, labels: [evil], nearest_hop: 2}], flagged_uses: null})}};
let html = safe(ui.investigateHtml(one));
assert.match(html, /at most 3/);
assert.match(html, /3 more are not shown/);
assert.match(html, /reached: not read, so unknown/);
assert.match(html, /Sanctions list: not checked/);
html = safe(ui.investigateHtml({...one, gaps: [], parts: {funding: part('not read'), sources_and_uses: part('not read'), paths: part('not read'), bridges: part('not read'), risk: part('not read', {band: null, factors: [], sanctions: 'not checked', labels: [], flagged_sources: null, flagged_uses: null})}}));
assert.match(html, /Not known\./);
assert.doesNotMatch(html, /None in what was read/, 'a part that failed does not read as empty');

// ---- side by side
const wallet = {address: A, read: true, labels: label, sanctions: evil, transfers: 1, whole_history: false, first_day: null, last_day: null, active_days: 0, counterparties: 1, first_funder: {address: A, scope: evil}, services: [{address: A, labels: label, in: 1, out: 0}]};
const half = {timestamp: null, amount: '1', asset: evil, direction: evil, tx_hash: evil}, steps = {state: 'similar order', statement: evil, skipped: [0, 1], stretch: [{wallets: [half, half], wait: [null, evil]}]};
html = safe(ui.compareHtml({network: 'bitcoin', wallets: [wallet, {address: evil, read: false, labels: [], sanctions: 'not checked'}], pairs: [{wallets: [A, evil], lead: 'unknown', reasons: [], shared_days: null, same_period: null, steps: null}, {wallets: [A, A], lead: 'no lead', reasons: [], shared_days: 0, same_period: false, steps}], steps_rule: evil, shared: [{address: A, service: true, labels: label, sanctions: evil, wallets: [{address: A, in: 1, out: 0, first: null, last: null}]}],
  shared_omitted: 2, not_read: [{address: evil, reason: evil}], sanctions_checked: false, rules: {[evil]: evil}, notes: [evil], retrieved_at: 'now'}));
assert.match(html, /Not read, so unknown/);
assert.match(html, /Sanctions list: not checked/);
assert.match(html, /one of the two was not read/);
assert.match(html, /1 steps; 0 and 1 other steps/);
assert.doesNotMatch(html, /same person|same owner/i);

// ---- past balance, evidence
html = safe(ui.historyHtml({...end, asked_day: evil, unread: 1, balances: [{asset: evil, contract: A, listed: evil, amount: null, state: 'not readable', reason: evil}, {asset: 'ETH', contract: null, listed: 'own coin', amount: '1', state: 'read'}]}));
assert.match(html, /That is not zero/);
html = safe(ui.evidenceHtml({...end, tx_hash: H, not_read: [evil], parts: {calls: {state: 'not read', reason: evil}, receipt: {state: 'read', reason: null}}, checks: [{check: evil, result: evil}], limitations: [evil], generated_at: 'now'}));
assert.match(html, /Not in the evidence/);
assert.match(html, /data-evidence-file/);

// ---- reconstruction
const recon = {...end, tx_hash: H, status: evil, sender: {address: A, transactions_before: null, balance_before: null, first_funder: null}, documented: {incident: evil, date: evil, source: evil}, gaps: [evil], labels: {[A]: label}, sanctioned: [A], sanctions_checked: false, flash_loans: [{lender: A, family: evil, asset: null, symbol: null, amount: null}],
  contracts_made: [{address: A, by: A}], called_contracts: [{address: A, new: true, blocks_before: 2, created_block: 5}, {address: A, new: null}], moves: [{step: 1, from: A, to: A, asset: A, symbol: evil, amount: null, kind: 'created'}, {step: 2, from: A, to: A, asset: null, symbol: 'ETH', amount: '1', kind: 'destroyed'}], moves_total: 9, net_receivers: [{address: A, received: [{amount: '1', symbol: evil}]}], net_complete: false};
html = safe(ui.reconstructionHtml(recon));
assert.match(html, /unknown amount of/);
assert.match(html, /The first 2 of 9/);
assert.match(html, /Not complete: some moves/);
assert.match(html, /the age of 1 is unknown/);
assert.doesNotMatch(html, /attacker|stolen|exploit/i);

// ---- several transactions
const step = {number: 1, tx_hash: evil, block: 5, index: 1, time: null, seconds_after_first: null, status: evil, sender: A, documented: {incident: evil}, flash_loans: 0, contracts_made: 1, moves: 2, gained: [{address: A, received: [{amount: '1', symbol: evil}]}], gaps: [evil]};
const joined = {...end, asked: 3, transactions: [step, {...step, number: 2, documented: null, gained: [], gaps: [], seconds_after_first: 90}], not_read: [{tx_hash: evil, reason: evil}], labels: {[A]: label}, sanctions_checked: false, sums_complete: false, gained: [{address: A, received: [{amount: '2', symbol: null, asset: null}]}], gained_total: 5, shared_total: 9,
  shared: [{address: A, in: [{number: 1, roles: [evil]}, {number: 2, roles: ['sent it']}], service: true, sanctioned: true, only_called: false}, {address: A, in: [{number: 1, roles: ['was called in it']}, {number: 2, roles: ['was called in it']}], service: false, sanctioned: false, only_called: true}]};
html = safe(ui.incidentHtml(joined));
for (const word of [/2 of 3 transactions in order/, /Not read, so missing/, /these sums can be wrong/, /The first 2 of 9/, /on the sanctions list/, /not checked/]) assert.match(html, word);
assert.doesNotMatch(html, /attacker|stolen|exploit|same person/i);
html = safe(ui.incidentHtml({...joined, shared: [], shared_total: 0, gained: [], gained_total: 0, not_read: [], sums_complete: true}));
assert.doesNotMatch(html, /can be wrong|Not read, so missing/);

// ---- lending, real-world assets
const position = {market: evil, collateral_usd: '2', debt_usd: null, health: '0.9', state: 'can be liquidated', liquidation_threshold_percent: '80', assets: [{address: A, symbol: evil, supplied: null, borrowed: null, is_borrowed: true, used_as_collateral: false}], assets_omitted: 1};
html = safe(ui.lendingHtml({...end, positions: [position, {...position, collateral_usd: null, state: 'covered'}], not_read: [{market: evil, reason: evil}], markets_read: 1, markets: [evil], liquidations: {events: [{market: evil, block: 1, tx_hash: evil, debt_repaid: null, collateral_taken: '1', collateral_asset: evil, by: A}], from_block: 1, to_block: 2, problem: evil}}));
assert.match(html, /can be liquidated/);
html = safe(ui.lendingHtml({...end, positions: [], not_read: [], markets_read: 7, markets: [], liquidations: {events: [], from_block: null}}));
assert.match(html, /No position in the 7 market/);
assert.match(html, /Not read, so unknown/);
const accounts = [{address: A, amount: '1', percent: '5', labels: [evil], service: true}], holders = {total: '9', basis: evil, at_least: true, from_block: 5, accounts, read: 3, unread: 1, top1_percent: '5', top5_percent: null, top10_percent: null};
const lent = {...end, asset: A, symbol: evil, markets_read: 2, not_read: [{market: evil, reason: evil}], markets: [{market: evil, address: A, supply_rate_percent: '3.1', borrow_rate_percent: null, used_percent: '80', state: [evil], suppliers: holders, borrowers: {...holders, total: null, at_least: false, accounts: [], from_block: null}}]};
html = safe(ui.marketHtml(lent));
for (const word of [/at least 5%, unknown, unknown/, /Charges borrowers now:<\/span> unknown a year/, /1 not read/, /known service/]) assert.match(html, word);
assert.match(safe(ui.marketHtml({...lent, markets: []})), /None of the 2 market/);
html = ui.marketHtml({...lent, markets: [{...lent.markets[0], supply_rate_percent: '3.5708591823775404582074345', borrow_rate_percent: '0.0000001'}]});
assert.match(html, /3\.5708% a year/); assert.match(html, /less than 0\.0001% a year/);
const sumOf = {token: A, symbol: null, amount: null, raw: '7'}, order = {protocol: evil, contract: A, recognised: false, user: A, filler: null, asked: {sell: {...sumOf, means: 'at most'}, buy: [{...sumOf, means: 'at least', receiver: A}], deadline: evil, part: true}, left: {...sumOf, state: evil}, arrived: [{...sumOf, raw: null, state: 'unknown', note: evil}], why: evil, sell_network: 'optimism', buy_network: null};
html = safe(ui.ordersHtml({...end, status: evil, orders: [order, {...order, recognised: true, filler: A, asked: null, left: null, arrived: [], buy_network: 'arbitrum-one', fill_tx: evil}], orders_total: 5, labels: {[A]: [evil]}}));
for (const word of [/unverified contract/, /Any contract can write such an event/, /Only a part was carried out here/, /unknown amount of/, /The first 2 of 5 orders/, /optimism to unknown/, /filled in/]) assert.match(html, word);
assert.match(safe(ui.ordersHtml({...end, status: evil, orders: [], orders_total: 0, labels: {}})), /No filled order/);
const asset = {address: A, symbol: evil, issuer: evil, stands_for: evil, supply: null, paused: null, controls: {state: 'read', powers: {pause: ['pause()'], [evil]: [evil]}, upgradable: true}, held: null, holder_status: {question: 'frozen', answer: false}, not_read: [evil]};
html = safe(ui.assetsHtml({...end, wallet: A, powers: {pause: 'Stop all transfers'}, assets: [asset, {...asset, controls: null, holder_status: null, paused: true}, {...asset, controls: {state: 'unknown', reason: evil, powers: {}}}]}));
assert.match(html, /not frozen/);
assert.match(html, /not read, so unknown/);
assert.match(html, /paused now/);

// ---- asking and saving
(async () => {
  for (const k of Object.keys(CARDS)) $(k + 'Net').value = 'ethereum';
  $('compareAddress').value = 'one'; await run('compare');
  assert.match($('compareOut').innerHTML, /two to five/);
  $('compareAddress').value = 'one,\n two  three'; await run('compare');
  $('investigateAddress').value = 'abc'; await run('investigate');
  $('historical-balanceAddress').value = A; await run('historical-balance');
  assert.match($('historical-balanceOut').innerHTML, /Choose a day or enter a block/);
  $('historyDay').value = '2024-01-01'; await run('historical-balance');
  $('reconstructionAddress').value = A; await run('reconstruction');
  assert.match($('reconstructionOut').innerHTML, /64 hexadecimal/);
  $('reconstructionAddress').value = H; await run('reconstruction');
  $('real-world-assetsAddress').value = ''; await run('real-world-assets');
  $('incidentAddress').value = H; await run('incident');
  assert.match($('incidentOut').innerHTML, /two to ten/);
  $('incidentAddress').value = `${H}\n ${H},${H}\n`; await run('incident');
  assert.equal(asked.pop()[1].tx_hashes.length, 3);
  assert.deepEqual(asked.map(a => a[0]), ['/api/v1/intel/wallet-compare', '/api/v1/intel/investigate', `/api/v1/intel/historical-balance/ethereum/${A}?day=2024-01-01`, `/api/v1/intel/reconstruction/ethereum/${H}`, '/api/v1/intel/defi/ethereum/real-world-assets']);
  assert.equal(asked[0][1].addresses.join(), 'one,two,three');
  safe($('compareOut').innerHTML);
  asked.length = 0;
  $('investigateCase').value = 'CASE-1';
  const press = {target: {closest: () => ({disabled: false})}};
  answer = url => { if (url.endsWith('/links')) throw Error('no such case'); return {id: 'INV-9'}; };
  await ui.saveInvestigation(press, one);
  assert.match($('investigateSaved').textContent, /Saved as INV-9.*not linked to the case: no such case/);
  assert.equal(asked[0][1].graph.nodes.length, 1);
  assert.equal(asked[0][1].snapshot.graph, undefined);
  assert.equal(asked[1][1].reference, 'INV-9');
  assert.match(read('index.html'), /protocolchecks\.js.*investigationcards\.js/);
  console.log('investigation card UI checks passed');
})().catch(err => { console.error(err); process.exit(1); });
