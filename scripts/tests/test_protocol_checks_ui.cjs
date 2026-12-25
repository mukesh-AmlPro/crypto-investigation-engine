// S5.11.01, S5.9.01, S5.8.01: price feed, liquidity and dependency cards. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const elements = {}, $ = id => elements[id] = elements[id] || {value: '', innerHTML: ''};
let answer, asked = [];
const context = {escapeHtml, $, document: {addEventListener() {}, querySelectorAll: () => []}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`,
  txLink: (net, h) => `<button data-tx="${escapeHtml(h)}">tx</button>`, api: async url => { asked.push(url); return answer(url); }};
runInNewContext(read('protocolchecks.js'), context);
const {oracleHtml, liquidityHtml, dependenciesHtml, run} = context.protocolChecksUi;
const A = '0x' + 'a'.repeat(40), B = '0x' + 'b'.repeat(40), evil = '<img src=x onerror=alert(1)>';
const safe = html => { assert.doesNotMatch(html, /<img/); assert.doesNotMatch(html, /undefined|NaN|\[object/); return html; };

// ---- price feed
const feed = {address: A, description: evil, decimals: 8, raw_answer: '5', price: '2000', round: '1', updated_at: 'then', age_seconds: 4000, past_gaps_seconds: [3600, 60], longest_past_gap_seconds: 3600, aggregator: B, owner: B, in_feed_registry: true, notes: [evil]};
const pool = {address: B, official: true, fee_percent: '0.05', tokens: [{address: A, symbol: evil, held: '7'}, {address: B, symbol: null, held: null}], window_seconds: 1800};
const oracle = {network: 'ethereum', block: 9, block_time: 'now', feed, pool, state: 'COMPARED', reason: null, unit: evil, assumptions: [evil], twap: '1990', twap_at_update: null, pool_price_now: '1991', difference_percent: '+0.503',
  difference_at_update_percent: null, how_chosen: evil, notes: [evil], source: evil, retrieved_at: 'now'};
let html = safe(oracleHtml(oracle));
assert.match(html, /The feed is \+0\.503% from the pool's average price/);
assert.match(html, /difference was unknown/);
assert.match(html, /older than usual/);
assert.match(html, /an unknown amount of unnamed token/);
assert.match(html, /class="tablewrap"/);
html = safe(oracleHtml({...oracle, state: 'NOT_COMPARED', reason: evil, pool: null, unit: null, feed: {...feed, price: null, age_seconds: null, longest_past_gap_seconds: null, past_gaps_seconds: [], in_feed_registry: null, owner: null}}));
assert.match(html, /Not compared\./);
assert.doesNotMatch(html, /older than usual|The feed is/);
assert.match(html, /unknown, so whether this age is usual is unknown/);

// ---- liquidity
const removal = {block: 5, tx_hash: evil, signer: A, owner: null, paid_to: B, removes: 1, adds: 1, share_percent: '99.9531', shares: ['99.9531', '99.9531'], share_unknown: null, timestamp: 'then', amounts: ['5', null], raw_amounts: ['5', '6'], large: true,
  seconds_after_creation: 7224, blocks_after_creation: 600, by_creator: true};
const liquidity = {network: 'ethereum', pool: {address: A, kind: 'v2', factory: B, factory_official: false}, tokens: [{address: A, symbol: evil, held_now: null, removed: '5', added: '0'}, {address: B, symbol: 'WETH', held_now: '1', removed: '6', added: '6'}],
  created: {block: 1, time: 'born', tx_hash: evil, by: A, reason: null}, read: {from_block: 1, to_block: 9, whole_life: true}, older_before: null, first_blocks_before: null, removals_total: 2, additions_total: 1, passing_total: 3, looked_up: 2, large_total: 1,
  share_unknown_total: 1, removals: [removal, {...removal, signer: null, by_creator: null, share_percent: null, large: null, share_unknown: evil, timestamp: null, seconds_after_creation: null, blocks_after_creation: null, adds: 0}],
  signers: [{address: A, removals: 1, amounts: ['5', '6'], is_creator: true, facts: {labels: [{label: evil, classification: 'c', source: 's'}], sanctions: 'No match found', warning: [evil]}}], signers_total: 1, sanctions_checked: false,
  large_percent: '10', notes: [evil], source: evil, retrieved_at: 'now'};
html = safe(liquidityHtml(liquidity));
assert.match(html, /99\.95% <span class="badge b-warn">large/);
assert.match(html, /2\.0 hours after creation/);
assert.match(html, /also made the pool/);
assert.match(html, /unknown: &lt;img/);
assert.match(html, /Sanctions list: not checked/, 'without a list nothing reads as "no match"');
assert.match(html, /All blocks since the pool was made were read/);
assert.match(html, /factory not official/);
assert.doesNotMatch(html, /rug|scam|clean|safe/i);
const none = {...liquidity, removals_total: 0, removals: [], signers: [], share_unknown_total: 0};
assert.match(liquidityHtml(none), /No removal since the pool was made/);
html = safe(liquidityHtml({...none, read: {from_block: 5, to_block: 9, whole_life: false}, older_before: 4, first_blocks_before: 3, created: {block: null, time: null, by: null, reason: evil}}));
assert.match(html, /Not the whole history/);
assert.match(html, /Older blocks are unknown/);
assert.doesNotMatch(html, /No removal since/);
assert.match(html, /data-before="4".*data-before="3"/);

// ---- dependencies
const node = (address, step, type, extra = {}) => ({address, step, type, detail: null, notes: [], facts: {labels: [], sanctions: '', warning: []}, ...extra});
const graph = {network: 'ethereum', address: A, depth: 2, nodes: [node(A, 0, 'contract, type not known', {proxy: evil, notes: [evil]}), node(B, 1, 'price feed', {detail: evil}), node('0x' + 'c'.repeat(40), 1, 'unknown', {not_read: evil, facts: {labels: [{label: evil, classification: 'c', source: 's'}], sanctions: '', warning: [evil]}})],
  edges: [{from: A, to: B, relation: 'price source', how: [evil]}, {from: B, to: A, relation: 'control', how: ['owner()']}, {from: A, to: '0x' + 'c'.repeat(40), relation: 'contract', how: ['written in the code']}],
  types: {[evil]: 1, unknown: 1}, unknown_total: 1, complete: false, sanctions_checked: false, read: {from_block: 1, to_block: null}, notes: [evil], source: evil, retrieved_at: 'now'};
html = safe(dependenciesHtml(graph));
assert.match(html, /This list is not complete\. What 1 of these addresses are is unknown/);
assert.match(html, new RegExp(`data-feed="${B}"`));
assert.match(html, /stroke-dasharray/);
assert.match(html, /<svg[^>]*aria-hidden="true"/);
assert.match(html, /Sanctions list:<\/span> not checked/);
assert.equal((html.match(/<path /g) || []).length, 3);

// ---- asking
(async () => {
  answer = () => liquidity;
  await run('liquidity');
  assert.match($('liquidityOut').innerHTML, /40 hexadecimal/);
  assert.equal(asked.length, 0);
  $('liquidityNet').value = 'ethereum'; $('liquidityAddress').value = A;
  await run('liquidity');
  $('liquidityNet').value = 'polygon'; $('liquidityAddress').value = '';  // the buttons in an answer keep asking about that answer's pool
  await run('liquidity', '4');
  assert.deepEqual(asked, [`/api/v1/intel/defi/ethereum/liquidity/${A}`, `/api/v1/intel/defi/ethereum/liquidity/${A}?before=4`]);
  $('oracleNet').value = 'ethereum'; $('oracleAddress').value = A; $('oraclePool').value = 'x';
  await run('oracle');
  assert.match($('oracleOut').innerHTML, /leave it empty/);
  answer = () => { throw Error(evil); };
  $('oraclePool').value = B;
  await run('oracle');
  assert.match(asked.at(-1), new RegExp(`oracle/${A}\\?pool=${B}$`));
  safe($('oracleOut').innerHTML);
  assert.match(read('index.html'), /protocolchecks\.js/);
  console.log('protocol check UI checks passed');
})().catch(err => { console.error(err); process.exit(1); });
