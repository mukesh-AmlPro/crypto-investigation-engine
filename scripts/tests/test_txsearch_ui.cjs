'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/txsearch.js'), 'utf8'), ctx);

test('results escape values and say what did not match', () => {
  const html = ctx.txSearchUx.resultHtml({searched: 3, details_given: ['hash'], exact: 0, note: 'n', matches: [
    {score: '1/2', tx_hash: '0x<a>', timestamp: 't', direction: 'out', amount: '1', asset: 'ETH', counterparty: '0xb', not_matched: ['date']}]});
  assert.match(html, /0x&lt;a>/);
  assert.match(html, /<td>date<\/td>/);
  assert.match(ctx.txSearchUx.resultHtml({searched: 0, details_given: ['asset'], exact: 0, matches: []}), /No transfer/);
});
