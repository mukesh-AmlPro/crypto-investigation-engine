'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const root = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(root, 'frontend', f), 'utf8');
const chainText = read('intel.js').match(/function chainText\([\s\S]*?\n\}/)[0];
const text = runInNewContext(chainText + ';const netName = n => n;const document = {addEventListener() {}};' + read('contractcompare.js') + ';globalThis.contractCompareText');
const side = extra => ({network: 'ethereum', address: '0xa', compared_address: '0xa', proxy_type: null, error: null, bytes: 9, code_hash: '0x1', ...extra});

test('differences, proxies and versions are written out and hostile text stays on one line', () => {
  const out = text({result: 'same_except_constants', summary: 'S', first: side({proxy_type: 'x\nidentical', compared_address: '0xb'}), second: side(),
    functions: {first: 2, second: 2, shared: 2, percent: 100}, code_sequences: {first: 0, second: 0, shared: 0, percent: null},
    compilers: {first: '0.8.20', second: null}, changed_constants: [{first: '0x11', second: '0x22'}], changed_constants_total: 2, limits: 'L', source: 's', retrieved_at: 'r'});
  assert.match(out, /2 in both \(2 and 2\), 100% of all/);
  assert.match(out, /Code sequences of 8 operations: none found/);
  assert.match(out, /0\.8\.20 and not stated/);
  assert.match(out, /0x11\n  → 0x22\n  More are not shown/);
  assert.doesNotMatch(out, /^identical/m);
});

test('an unknown answer shows the reason and no figures', () => {
  const out = text({result: 'unknown', summary: 'unknown.', first: side(), second: side({error: 'There is no contract code at this address.'}), limits: 'L', source: 's', retrieved_at: 'r'});
  assert.match(out, /no contract code/);
  assert.doesNotMatch(out, /in both|Solidity/);
});
