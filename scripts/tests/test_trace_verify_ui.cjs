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
test('wallet counts are sent only when known; a possible gap is marked, escaped and never shown as complete', () => {
  const r = request({network: 'bitcoin', edges: [], path_to_target: ['b'], nodes: [{address: 'a', transactions_read: 3, history_complete: true}, {address: 'b', transactions_read: 125, history_complete: false}, {address: 'c', transactions_read: null}]});
  assert.deepEqual([...r.histories].map(h => h.address), ['b', 'a']);
  assert.equal('histories' in request({network: 'ethereum', edges: [], nodes: [{address: 'a'}]}), false);
  const base = {network: 'bitcoin', second_source: 'S', first_sources: [], results: [], checked_at: 'now', note: 'n', summary: {...zero, CONFIRMED: 1, compared: 1, transfers_checked: 1, transfers_in_trace: 1, transactions_checked: 1}};
  const html = render({...base, histories: {second_source: 'S', wallets_checked: 2, wallets_in_trace: 3, note: 'only opened wallets', results: [
    {address: 'a', read: 3, total: 3, state: 'ALL_READ', detail: 'ok'}, {address: '<i>', read: 2, total: 5, state: 'MISSING', detail: '<b>gap'}]}});
  assert.match(html, /1 of 2 checked wallets were read in full/); assert.match(html, /1 more wallets were not checked/); assert.match(html, /b-bad">May be missing/); assert.ok(!html.includes('<b>gap') && !html.includes('<i>'));
  assert.match(render({...base, histories: {second_source: 'N', counts: 'sent', wallets_checked: 1, wallets_in_trace: 1, note: 'n', results: [{address: 'a', read: 3, total: 3, state: 'ALL_READ', detail: 'ok'}]}}), /For 1 of 1 checked wallets every sent transaction was read/);
  assert.match(render({...base, histories: null}), /was not compared with a second source/);
});
test('received transfers: each state has its own words, lists are escaped and an unread part is never called complete', () => {
  const row = {address: 'a', blocks_searched: 10, blocks_in_range: 10, same: 2, missing_count: 0, missing: [], extra_count: 0, extra: [], left_out: 0, unclear: 0, rows_not_searched: 0, detail: null};
  const base = {network: 'ethereum', second_source: 'S', first_sources: [], results: [], checked_at: 'now', note: 'n', summary: {...zero, CONFIRMED: 1, compared: 1, transfers_checked: 1, transfers_in_trace: 1, transactions_checked: 1}};
  const show = (...results) => render({...base, received: {second_source: 'node', wallets_checked: results.length, wallets_in_trace: 6, note: 'tokens only', results}});
  const html = show({...row, state: 'SAME', native: {state: 'SAME', detail: 'sum agrees'}}, {...row, state: 'PARTIAL', blocks_in_range: 26000000, rows_not_searched: 1},
    {...row, state: 'MISSING', missing_count: 22, missing: [{tx_hash: 't1', from: 'p', asset: '<b>X', amount: '5', possible_fake: true}]},
    {...row, state: 'EXTRA', extra_count: 1, extra: [{tx_hash: 't2', from: 'q'}]}, {address: 'z', state: 'NOT_CHECKABLE', detail: 'no answer', native: {state: 'NOT_CHECKED', detail: 'old balance'}});
  assert.match(html, /1 the same, 1 the same in the part that was read, 1 with missing transfers, 1 with extra transfers, 1 not checkable\. 1 more wallet not checked/);
  assert.match(html, /10 of 26,000,000 blocks were searched; 1 known transfer lie/); assert.match(html, /21 more are not listed/); assert.match(html, /possible fake token/);
  assert.match(html, /Extra in the trace: 1/); assert.match(html, /b-warn">Coin not checked/); assert.ok(!html.includes('<b>X') && !html.includes('undefined'));
  assert.match(render({...base, received: {results: [], message: 'nodes refuse'}}), /nodes refuse/);
  assert.equal(request({network: 'e', edges: [], nodes: [], received_reads: [1]}).received.length, 1); assert.equal('received' in request({network: 'e', edges: [], nodes: []}), false);
});
