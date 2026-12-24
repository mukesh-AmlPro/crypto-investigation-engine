const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const ctx = vm.createContext({esc, short: v => v, txLink: (n, h) => `[tx ${esc(h)}]`, addrLink: (n, a) => `[${esc(a)}]`});
vm.runInContext(read('finding-review.js'), ctx);
const {review, html, pathTo} = ctx.findingReview;
const move = (tx_hash, from, to, amount, day, extra = {}) => ({tx_hash, from, to, amount, asset: 'USDT', contract: 'C', timestamp: `2026-0${day > 31 ? 2 : 1}-${String(day > 31 ? day - 31 : day).padStart(2, '0')}T00:00:00Z`, ...extra});
const node = (address, extra = {}) => ({address, labels: [], expanded: true, history_coverage: 'COMPLETE', ...extra});
const row = {address: 'B', kind: 'arrived', at_least: '0', at_most: '5', rules: {fifo: '0', lifo: '5', pro_rata: null}, not_given_because: {pro_rata: ['A']}, mixed_in: ['A'], transactions: ['t2']};
const trace = (edges, extra = {}) => ({network: 'tron', seed: 'S', nodes: [node('S'), node('A'), node('B', {expanded: false})], edges, exposures: [], filters: {}, ...extra});
const has = (list, words, tx) => list.some(p => words.test(p.text) && (!tx || p.transactions.includes(tx)));
const base = [move('t1', 'S', 'A', '10', 1), move('t2', 'A', 'B', '10', 2)];

test('a clean path: each step with its transaction, exact amounts and what is not known', () => {
  const r = review(trace(base), 'B', null);
  assert.deepEqual([...r.path], ['S', 'A', 'B']);
  assert.ok(has(r.supports, /Step 1: 1 recorded transfer/, 't1')); assert.ok(has(r.supports, /Step 2/, 't2')); assert.ok(has(r.supports, /exactly the 10 USDT/, 't2'));
  assert.equal(r.against.length, 0);
  assert.ok(has(r.missing, /A has no label/)); assert.ok(has(r.missing, /not checked with a second source/, 't1')); assert.ok(has(r.missing, /did not open this wallet/));
  assert.ok(!/score|probab|%/i.test(JSON.stringify(r)));
});
test('order, amounts, time gaps, asset changes and services speak against it', () => {
  assert.ok(has(review(trace([move('t1', 'S', 'A', '10', 5), move('t2', 'A', 'B', '10', 2)]), 'B').against, /older than the money that arrived/, 't2'));
  assert.ok(has(review(trace([base[0], move('t2', 'A', 'B', '10.3', 2)]), 'B').against, /At least 0\.3 did not come by this path/, 't2'));
  assert.ok(has(review(trace([base[0], move('t2', 'A', 'B', '9.9', 2)]), 'B').against, /sent on 9\.9 of the 10/));
  assert.ok(has(review(trace([base[0], move('t2', 'A', 'B', '10', 40)]), 'B').against, /rested 39 days/, 't2'));
  assert.ok(has(review(trace([base[0], move('t2', 'A', 'B', '10', 2, {contract: 'other'})]), 'B').against, /No single asset/));
  const service = trace(base); service.nodes[1].labels = [{category: 'exchange', label: 'X'}];
  assert.ok(has(review(service, 'B').against, /shared service \(exchange\)/));
  assert.ok(has(review(trace([base[0], {...base[1], status: 'failed', flags: ['dust_token']}]), 'B').against, /failed or is not confirmed/, 't2'));
});
test('block numbers decide the order where block times run backwards', () => {
  const r = review(trace([{...base[0], block: 100, timestamp: '2026-01-02T00:00:00Z'}, {...base[1], block: 101, timestamp: '2026-01-01T00:00:00Z'}]), 'B');
  assert.ok(!has(r.against, /older than/));
});
test('coverage gaps and the second source are each on the right side', () => {
  const t = trace(base); t.nodes[1].history_coverage = 'PARTIAL';
  assert.ok(has(review(t, 'B').missing, /read only in part/));
  const seen = {second_source: 'node', results: [{...base[0], state: 'CONFIRMED'}, {...base[1], state: 'DIFFERENT'}]}, r = review(t, 'B', seen);
  assert.ok(has(r.supports, /1 of 2 transfers on the path were confirmed/, 't1')); assert.ok(has(r.against, /shows 1 transfer on the path differently/, 't2'));
  assert.ok(has(review(t, 'B', {second_source: 'node', results: [{...base[0], state: 'NOT_FOUND'}]}).missing, /2 of 2 transfers/, 't2'));
  assert.ok(has(review(t, 'B', {status: 'NO_SECOND_SOURCE', results: []}).missing, /no second source for this network/));
});
test('the range of the money is used on both sides and unknown rules are missing, not zero', () => {
  const flow = r => ({fund_flow: {available: true, assets: [{asset: 'USDT', contract: 'C', traced: '10', destinations: [{...row, ...r}]}]}});
  const r = review(trace(base, flow({})), 'B');
  assert.ok(has(r.against, /can be other money/, 't2')); assert.ok(has(r.against, /1 of the 3 accounting rules puts no traced/)); assert.ok(has(r.missing, /1 of the 3 accounting rules cannot be given/));
  assert.ok(has(review(trace(base, flow({at_least: '3'})), 'B').supports, /At least 3 USDT/, 't2'));
});
test('money that ran to the start wallet is read in its own direction; no path is said plainly', () => {
  assert.deepEqual([...pathTo(trace([move('1', 'B', 'A', '1', 1), move('2', 'A', 'S', '1', 2)]), 'B')], ['B', 'A', 'S']);
  assert.ok(has(review(trace([base[0]]), 'B').missing, /no path of transfers/));
});
test('text from the chain is escaped, and an empty part does not claim that all is well', () => {
  const bad = '<img src=x>', r = review(trace([{...base[0], asset: bad, tx_hash: bad}, {...base[1], asset: bad}]), 'B');
  const out = html(r, 'tron'); assert.ok(!out.includes('<img')); assert.match(out, /not a score/); assert.match(out, /Fixed rules/);
  assert.match(html({...r, missing: []}, 'tron'), /Other gaps are possible/);
});
test('the page has the review, renews it after a second-source check and exports it', () => {
  assert.match(read('index.html'), /id="gReviewPick"/); assert.match(read('index.html'), /src="finding-review\.js"/);
  assert.match(read('trace-verify.js'), /findingReview\.refresh\(\)/); assert.match(read('intel.js'), /finding_reviews: globalThis\.findingReview\?\.exported\(\)/);
  assert.match(read('fund-range.js'), /data-review="\$\{esc\(r\.address\)\}"/);
});
