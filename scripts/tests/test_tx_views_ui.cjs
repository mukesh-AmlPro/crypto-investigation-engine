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

test('many transfers get exact per-asset totals, distinct parties and a cut-list warning (S4.6.01)', () => {
  const a = '0x' + '11'.repeat(20), b = '0x' + '22'.repeat(20), c = '0x' + '33'.repeat(20);
  const usdt = '0x' + 'aa'.repeat(20), fake = '0x' + 'bb'.repeat(20), nft = '0x' + 'cc'.repeat(20);
  const transfers = [
    {from_address: a, to_address: b, amount: '0.1', asset: 'USDT', contract: usdt, kind: 'token'},
    {from_address: a, to_address: c, amount: '0.2', asset: 'USDT', contract: usdt, kind: 'token'},
    {from_address: a.toUpperCase().replace('0X', '0x'), to_address: b, amount: '9007199254740993.000000000000000001', asset: 'USDT', contract: usdt, kind: 'token'},
    {from_address: b, to_address: c, amount: null, asset: 'USDT', contract: usdt, kind: 'token'},
    {from_address: c, to_address: a, amount: '5', asset: 'USDT', contract: fake, kind: 'token'},
    {from_address: c, to_address: a, amount: '1', asset: 'PUNK', contract: nft, kind: 'nft', token_id: '0'},
    {from_address: c, to_address: b, amount: '1', asset: 'PUNK', contract: nft, kind: 'nft', token_id: '7'},
  ];
  const result = transactionSummary({status: 'success', transfers, transfers_truncated: true});
  assert.match(result, /Normalized transfer records \(7\): .*; 2 more not listed\./);
  assert.match(result, /Across all 7 listed records: 3 sender\(s\), 3 receiver\(s\); /);
  assert.match(result, /9007199254740993\.300000000000000001 USDT \(contract 0xaaaaaaaaaa…\) in 4 transfer\(s\), 1 without a readable amount/);
  assert.match(result, /5 USDT \(contract 0xbbbbbbbbbb…\) in 1 transfer\(s\)/);
  assert.match(result, /2 NFT or multi-token transfer\(s\) of PUNK/);
  assert.doesNotMatch(result, /PUNK \(contract/);
  assert.match(result, /Totals add listed records only and are not netted between parties\./);
  assert.match(result, /The source returned only part of the transfers of this transaction; counts and totals cover the listed records only\./);
});

test('five or fewer transfers keep the short wording and no aggregate (S4.6.01)', () => {
  const result = transactionSummary({status: 'success', transfers: [{from_address: 'x', to_address: 'y', amount: '1', asset: 'ETH', kind: 'native'}]});
  assert.doesNotMatch(result, /Across all|only part of the transfers/);
});
