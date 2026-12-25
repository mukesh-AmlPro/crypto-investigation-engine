// S5.11.03, S5.11.04, S5.8.02, S5.8.04, S5.10.02, S5.10.03: the cards of protocolfacts.js. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const elements = {}, $ = id => elements[id] = elements[id] || {value: '', innerHTML: ''}, asked = [];
const context = createContext({escapeHtml, $, document: {addEventListener() {}, querySelectorAll: () => []}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`,
  txLink: (net, h) => `<button data-tx="${escapeHtml(h)}">tx</button>`, api: async url => { asked.push(url); throw Error(evil); }});
runInContext(read('protocolchecks.js'), context);
runInContext(read('protocolfacts.js'), context);
const {bridgeHtml, invariantsHtml, protocolHtml, stakingHtml, vestingHtml} = context.protocolFactsUi, {run, CARDS} = context.protocolChecksUi;
const A = '0x' + 'a'.repeat(40), B = '0x' + 'b'.repeat(40), evil = '<img src=x onerror=alert(1)>', end = {notes: [evil], source: evil, retrieved_at: 'now'};
const safe = html => { assert.doesNotMatch(html, /<img/); assert.doesNotMatch(html, /undefined|NaN|\[object/); return html; };
assert.equal(Object.keys(CARDS).length, 8, "the contract card needs contractcompare.js");

const bridge = {network: 'optimism', token: {address: A, symbol: evil}, ethereum_token: {address: B, symbol: 'USDT'}, lock: B, lock_read_from: evil, confirmed: [evil], minted: '10', locked: '9', state: 'MORE_MINTED', reason: null, difference: '-1',
  difference_percent: '-10.000', minted_at: {network: 'optimism', block: 1, time: 't'}, locked_at: {network: 'ethereum', block: 2, time: 't'}, seconds_apart: 24, ...end};
let html = safe(bridgeHtml(bridge));
assert.match(html, /more was minted than was locked/);
assert.doesNotMatch(html, /shortfall|insolven|missing funds/i);
html = safe(bridgeHtml({...bridge, state: 'NOT_COMPARED', reason: evil, ethereum_token: null, lock: null, lock_read_from: null, confirmed: [], locked: null, difference: null, difference_percent: null}));
assert.match(html, /Not compared/);
assert.match(html, /not given/);
assert.match(bridgeHtml({...bridge, state: 'x'}), /Unknown result/);

const rule = result => ({form: evil, rule: evil, note: evil, result, values: [{name: evil, amount: null, unit: evil}]});
html = safe(invariantsHtml({network: 'ethereum', address: A, block: 1, block_time: null, rules: [rule('holds'), rule('does not hold'), rule('could not be read')], forms_not_read: [], ...end}));
assert.equal((html.match(/b-warn/g) || []).length, 2, 'only a rule that holds has no warning');
assert.match(invariantsHtml({network: 'ethereum', address: A, block: 1, rules: [], forms_not_read: [], ...end}), /No stated rule fits this contract\. That says nothing/);

const side = {address: A, type: 'token', detail: evil, proxy: evil, labels: [{label: evil, classification: 'c', source: 's'}], controls: [{address: B, how: ['owner()'], type: 'Safe', detail: null}],
  changes: {events: [{event: evil, block: 1, tx_hash: evil}], omitted: 1, from_block: 1, to_block: 9}, feeds: [{address: B, description: evil, price: null, age_seconds: null, older_than_usual: null}, {address: B, description: 'x', price: '1', age_seconds: 9, older_than_usual: true}],
  rules: [rule('holds')], warnings: [{address: B, roles: [{relation: 'control', of: A, of_name: evil}], reasons: [evil]}], sanctions_checked: false, incidents: [{address: B, roles: [{relation: 'itself', of: null, of_name: null}], scam_type: evil, reviewed_at: null}],
  addresses_found: 3, gaps: [evil]};
html = safe(protocolHtml({network: 'ethereum', protocols: [side, {...side, controls: [], changes: null, feeds: null, rules: null, warnings: [], incidents: []}], shared: [{address: B, type: 'unknown', detail: null, roles: [[{relation: 'control', of: A, of_name: 'USDC'}], [{relation: 'token', of: A, of_name: null}]], warning: [evil]}], ...end}));
assert.match(html, /What both depend on/);
assert.match(html, /controls USDC/);
assert.match(html, /None among the 3 addresses found; the sanctions list was not checked/);
assert.equal((html.match(/Not read, so unknown\./g) || []).length, 2);
assert.match(html, /What is missing/);
assert.match(protocolHtml({network: 'ethereum', protocols: [], shared: [], ...end}), /does not show that nothing is shared/);

const staking = {network: 'ethereum', address: A, block: 1, block_time: 't', holdings: [{address: B, symbol: evil, protocol: evil, kind: evil, amount: '1', represents: null, unit: 'ETH', rate: null, note: evil}, {address: B, symbol: 'rETH', protocol: 'x', kind: 'k', amount: '2', represents: '3', unit: 'ETH', rate: '1.5', rate_source: evil}],
  looked_for: [{symbol: 'rETH'}, {symbol: evil}], not_read: [], eigenlayer: {operator: null, deposits: [{strategy: B, shares: '5', token: null, amount: null}], omitted: 1, native_eth: null, note: evil}, ...end};
html = safe(stakingHtml(staking));
assert.match(html, /1 rETH = 1\.5 ETH/);
assert.match(html, /unknown \(5 shares\)/);
html = safe(stakingHtml({...staking, holdings: [], not_read: ['rETH'], eigenlayer: null}));
assert.match(html, /None of the 1 tokens that were read/);
assert.match(html, /Not read, so unknown/);

const vest = {network: 'ethereum', address: A, block: 1, block_time: 't', form: evil, stream: 3, token: {address: B, symbol: evil}, recipient: null, sender: B, start: null, cliff: null, end: 't', status: evil, cancelable: true,
  amounts: {total: null, vested: '1', released: null, ready: null, locked: null, returned: '0'}, later: [{time: 't', vested: null}], ...end};
html = safe(vestingHtml(vest));
assert.match(html, /<b>unknown still locked<\/b>/);
assert.match(html, /Returned to the sender/);
assert.doesNotMatch(vestingHtml({...vest, amounts: {total: '1'}}), /Returned to the sender/);

(async () => {
  for (const k of Object.keys(CARDS)) { $(k + 'Net').value = 'ethereum'; $(k + 'Address').value = A; }
  $('vestingToken').value = B; $('vestingStream').value = '3'; $('protocolOther').value = B;
  await run('vesting'); await run('protocol'); await run('bridge-reserves');
  assert.deepEqual(asked, [`/api/v1/intel/defi/ethereum/vesting/${A}?token=${B}&stream=3`, `/api/v1/intel/defi/ethereum/protocol/${A}?other=${B}`, `/api/v1/intel/defi/ethereum/bridge-reserves/${A}`]);
  safe($('vestingOut').innerHTML);
  $('vestingStream').value = '-1'; await run('vesting');
  assert.match($('vestingOut').innerHTML, /whole number/);
  assert.equal(asked.length, 3);
  assert.match(read('index.html'), /protocolchecks\.js.*protocolfacts\.js/);
  console.log('protocol facts UI checks passed');
})().catch(err => { console.error(err); process.exit(1); });
