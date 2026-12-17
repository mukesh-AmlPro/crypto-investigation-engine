'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'frontend/intel.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'frontend/index.html'), 'utf8');
const helper = source.match(/function transactionSummary\(tx, decoded = null\) \{[\s\S]*?\n\}/);
assert.ok(helper, 'plain-language summary helper exists');
const transactionSummary = runInNewContext(helper[0] + '; transactionSummary');

test('summary uses provider transaction fields and names normalized transfer records', () => {
  const result = transactionSummary({
    status: 'success',
    transfers: [{from_address: '0xFROM', to_address: '0xTO', amount: '1.5', asset: 'ETH', kind: 'native'}]
  });
  assert.match(result, /Provider-reported status: success/);
  assert.match(result, /Normalized transfer records \(1\)/);
  assert.match(result, /1\.5 ETH/);
  assert.match(result, /does not establish intent, ownership, or complete activity/);
});

test('empty or unknown transaction evidence is described without claiming no movement', () => {
  const result = transactionSummary({status: null, transfers: []});
  assert.match(result, /Provider-reported status: unavailable/);
  assert.match(result, /No transfer records were returned/);
  assert.match(result, /does not establish that no value moved/);
  assert.match(result, /no event detail is inferred/);
});

test('decoded receipt events enrich the summary with decoder output and truncation state', () => {
  const result = transactionSummary(
    {status: 'success', transfers: []},
    {decoded_count: 1, log_count: 4, truncated: true, events: [
      {action: 'swap', event: 'Swap(address,uint256)', attribution: {level: 'OFFICIAL CONTRACT'}}
    ]}
  );
  assert.match(result, /Receipt decoder result: 1 catalogued event\(s\) from 4 log\(s\)/);
  assert.match(result, /swap \(Swap\(address,uint256\); attribution OFFICIAL CONTRACT\)/);
  assert.match(result, /decoder reports truncated results/);
});

test('no decoded event is not presented as proof of no DeFi interaction', () => {
  const result = transactionSummary({transfers: []}, {decoded_count: 0, log_count: 2, events: []});
  assert.match(result, /No catalogued DeFi event was decoded/);
  assert.match(result, /does not mean no DeFi interaction occurred/);
});

test('summary is connected to transaction and decoder UI while technical and raw views remain available', () => {
  assert.match(html, /id="txSummary"[^>]*aria-live="polite"/);
  assert.match(source, /renderTxSummary\(t\)/);
  assert.match(source, /renderTxSummary\(TX, d\)/);
  assert.match(html, /id="txRawBtn"/);
  assert.match(source, /JSON\.stringify\(t, null, 2\)/);
  assert.match(html, /id="txDefi"/);
});

test('missing counts, malformed rows and truncated decoder output cannot imply no events', () => {
  for (const decoded of [
    {decoded_count: null, log_count: null, events: []},
    {decoded_count: 3, events: []}, {decoded_count: 0, events: [null]},
    {decoded_count: 0, truncated: true, events: []}, {decoded_count: 0}
  ]) {
    const result = transactionSummary({transfers:[null]}, decoded);
    assert.match(result, /Malformed transfer entries/);
    assert.match(result, /Decoded event details are unavailable/);
    assert.doesNotMatch(result, /No catalogued DeFi event|from 0 log/);
  }
});

test('a previous transaction cannot overwrite the active decoder view', async () => {
  const listener = source.match(/\$\('txDefiBtn'\)\.addEventListener[\s\S]*?\n\}\);/)[0];
  for (const fail of [false, true]) {
    let click, finish;
    const button = {addEventListener: (_, fn) => { click = fn; }};
    const panel = {innerHTML:'current'};
    const summaries = [];
    const context = {
      TX:{network:'ethereum', tx_hash:'old'},
      $: id => id === 'txDefiBtn' ? button : panel,
      api: () => new Promise((resolve, reject) => { finish = fail ? reject : resolve; }),
      renderTxSummary: tx => summaries.push(tx), esc: String
    };
    runInNewContext(listener, context);
    const previous = click();
    context.TX = {network:'ethereum', tx_hash:'current'};
    finish(new Error('stale'));
    await previous;
    assert.deepEqual(summaries, []);
    assert.equal(panel.innerHTML, 'current');
    assert.equal(button.disabled, true);
  }
});
