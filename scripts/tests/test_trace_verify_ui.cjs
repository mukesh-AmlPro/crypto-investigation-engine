const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const ctx = vm.createContext({esc, fmtTime: v => v, table: (h, r) => r.map(x => x.join('|')).join('\n'), txLink: (n, h) => esc(h), addrLink: (n, a) => esc(a)});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../frontend/trace-verify.js'), 'utf8'), ctx);
const {request, render} = ctx.traceVerify;
const zero = {CONFIRMED: 0, DIFFERENT: 0, NOT_FOUND: 0, UNAVAILABLE: 0, NOT_CHECKABLE: 0};

test('the request keeps only transfers with a transaction and puts the path and flagged wallets first', () => {
  const r = request({network: 'bitcoin', path_to_target: ['a', 'b'], nodes: [{address: 'x', flagged: true}, {address: 'y'}],
    edges: [{from: 'a', to: 'b', tx_hash: 'h', amount: 1.5, labels: ['private'], hop: 2}, {from: 'a', to: 'b'}]});
  assert.equal(r.edges.length, 1); assert.equal(r.edges[0].amount, '1.5'); assert.equal(r.edges[0].labels, undefined);
  assert.deepEqual([...r.priority], ['a', 'b', 'x']);
});
test('differences are shown first and escaped; a clean result says what was not checked', () => {
  const base = {network: 'bitcoin', second_source: 'mempool.space', first_sources: ['A'], checked_at: 'now', note: 'note'};
  const bad = render({...base, results: [{state: 'UNAVAILABLE', tx_hash: 'later'}, {state: 'DIFFERENT', tx_hash: 'first', detail: '<img>', amount: '1'}],
    summary: {...zero, CONFIRMED: 3, DIFFERENT: 1, UNAVAILABLE: 1, compared: 4, transfers_checked: 5, transfers_in_trace: 5, transactions_checked: 5}});
  assert.match(bad, /Differences found/); assert.match(bad, /3 of 4 compared/); assert.ok(bad.indexOf('first') < bad.indexOf('later')); assert.ok(!bad.includes('<img>'));
  const ok = render({...base, results: [], summary: {...zero, CONFIRMED: 25, compared: 25, transfers_checked: 25, transfers_in_trace: 40, transactions_checked: 25}});
  assert.match(ok, /Confirmed/); assert.match(ok, /15 transfers were not checked/);
  const none = render({...base, results: [], summary: {...zero, UNAVAILABLE: 2, compared: 0, transfers_checked: 2, transfers_in_trace: 2, transactions_checked: 2}});
  assert.match(none, /Not verified/); assert.ok(!/b-ok/.test(none));
});
test('a network without a second source is said plainly', () => assert.match(render({status: 'NO_SECOND_SOURCE', message: 'no second source'}), /no second source/));
