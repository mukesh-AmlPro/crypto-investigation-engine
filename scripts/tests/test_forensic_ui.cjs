'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const read = name => fs.readFileSync(require('node:path').join(__dirname, '../../frontend', name), 'utf8');
const seed = '0x' + 'a'.repeat(40);
function mount(profile = {}, trace = {}, failure = 0) {
  let click;
  const calls = [];
  const elements = {
    traceForm: {insertAdjacentHTML(_, html) { assert.match(html, /Investigate and create case/); }},
    forensicRun: {addEventListener(_, fn) { click = fn; }},
    forensicResult: {}, trSeed: {value: seed}, trNetwork: {value: 'ethereum'}
  };
  vm.runInNewContext(read('forensic.js'), {
    document: {getElementById: id => elements[id]},
    api: async (url, options) => {
      calls.push([url, options && JSON.parse(options.body)]);
      if (calls.length === failure) throw new Error('Denied');
      return [{network: 'ethereum', address: seed, ...profile},
        {network: 'ethereum', seed, edges: [], generated_at: '2026-12-22', ...trace},
        {case: {id: 'C1'}}][calls.length - 1];
    }
  });
  return {click, calls, elements, result: elements.forensicResult};
}

test('one bounded run saves a wallet link and sampled evidence despite duplicate clicks', async () => {
  assert.match(read('index.html'), /src="forensic.js" defer/);
  const transfer = {amount: '3', asset: 'ETH', tx_hash: 'tx1', source: 'fixture'};
  const ui = mount({first_funder: {...transfer, scope: 'earliest in sample', address: 'Alice'},
    risk: {band: 'High'}, transfers: [{...transfer, direction: 'in', from_address: 'Alice'},
      {...transfer, direction: 'out', to_address: 'Bob'}]},
  {edges: Array(14).fill({...transfer, hop: 1, from: seed, to: 'Bob'}),
    exposures: [{exposure: 'Indirect', path: [seed, 'Bob', 'X']}],
    dead_ends: {endpoints: [{reason: 'bridge', address: 'X', hop: 2}]},
    completeness: {gap_count: 1, gaps: [{title: 'Missing history'}]}});
  await Promise.all([ui.click(), ui.click()]);
  assert.equal(ui.calls.length, 3);
  assert.equal(ui.calls[0][0], '/api/v1/intel/wallet/ethereum/' + seed + '?pages=1&trace_hops=0');
  assert.deepEqual(ui.calls[1], ['/api/v1/intel/trace', {network: 'ethereum', seed, direction: 'both', max_hops: 2, max_addresses: 10}]);
  const [url, payload] = ui.calls[2];
  assert.equal(url, '/api/v1/case-intake/case');
  assert.deepEqual(payload.selections, [{kind: 'wallet', network: 'ethereum', reference: seed}]);
  for (const part of ['earliest in sample', 'No ownership', 'Sources', 'Uses', 'High', 'Bob -> X',
    'Hop 2 | X', 'Missing history', '12 of 14', 'tx1 | fixture']) assert.ok(payload.text.includes(part), part);
  assert.equal(ui.result.textContent, 'Saved to case C1\n' + payload.text);
});

test('empty samples and unavailable histories stay explicit, save failure preserves report', async () => {
  const ui = mount({coverage: {history_error: true}}, {errors: [{}]}, 3);
  await ui.click();
  assert.match(ui.result.textContent, /Save unconfirmed.*history: unavailable.*Funder unavailable.*failed histories: 1.*Denied/s);
  assert.equal(ui.elements.forensicRun.disabled, false);
});

test('invalid seed, failed reads and mismatched subjects never create cases', async () => {
  const empty = mount();
  empty.elements.trSeed.value = ' ';
  await empty.click();
  assert.equal(empty.calls.length, 0);
  for (const ui of [mount({}, {}, 1), mount({}, {}, 2), mount({}, {seed: 'other'})]) {
    await ui.click();
    assert.ok(ui.calls.length <= 2);
    assert.match(ui.result.textContent, /stopped before saving/);
  }
});
