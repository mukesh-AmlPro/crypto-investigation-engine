'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const src = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/monitoring.js'), 'utf8');

test('the coordinated wallets alert names the wallets and the innocent explanation', () => {
  const ctx = {e: s => String(s == null ? '' : s).replace(/</g, '&lt;')};
  vm.runInNewContext(src.slice(src.indexOf('  function behaviourExplanation'), src.indexOf('  function alertTransaction')), ctx);
  const html = ctx.behaviourExplanation({id: 'a', alert_type: 'coordinated_wallets', details: {wallet_count: 3, direction: 'out', counterparty: '<hub>', wallets: ['w1', 'w2', 'w3']}});
  assert.match(html, /3 wallets you watch sent to &lt;hub>/);
  assert.match(html, /w1, w2, w3/);
  assert.match(html, /popular service that AMLPro has no label for/);
});
