const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function ui() {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  return ctx.caseMembersUi;
}

const HEX = 'ab'.repeat(32);
const suggested = {occurred_on: '2026-11-01', asset: 'USDT', amount: '1500.5', tx_hash: HEX, network: 'tron', reported_value: '1500.12', reported_currency: 'USD'};
const rec = (over = {}) => ({id: 'r1', label: 'Exchange <b>e-mail</b>', char_count: 300, text_sha256: 'f'.repeat(64), created_by: 'a@example.test',
  created_at: '2026-12-24T00:00:00Z', dropped: {'e-mail address': 1},
  candidates: {transactions: [{tx_hash: HEX, networks: ['tron']}], addresses: [{address: '<i>T</i>', networks: ['evm']}],
    amounts: [{amount: '1500.5', asset: 'USDT', fee: false}, {amount: '1', asset: 'USDT', fee: true}],
    reported_values: [{amount: '1500.12', currency: 'USD'}],
    dates: [{value: null, raw: '03/04/2026', ambiguous: true, readings: ['2026-03-04', '2026-04-03']}], networks_named: ['tron'],
    suggested_loss_entry: suggested, not_suggested_because: []}, ...over});

test('receipt list escapes text, shows candidates and offers a prefill only when one entry is suggested', () => {
  const u = ui();
  const html = u.receiptHtml({note: 'n', items: [rec(), rec({id: 'r2', candidates: {transactions: [], amounts: [], dates: [],
    suggested_loss_entry: null, not_suggested_because: ['no transaction hash', 'no date']}})]});
  assert.match(html, /Exchange &lt;b&gt;e-mail&lt;\/b&gt;/);
  assert.doesNotMatch(html, /<b>e-mail|<i>T<\/i>/);
  assert.match(html, /&lt;i&gt;T&lt;\/i&gt;<\/span> \(EVM network\)/);
  assert.match(html, /1 USDT \(fee\)/);
  assert.match(html, /03\/04\/2026 \(ambiguous: 2026-03-04 or 2026-04-03\)/);
  assert.match(html, /Dropped, not stored: 1 e-mail address/);
  assert.match(html, /data-receipt-prefill="r1"/);
  assert.doesNotMatch(html, /data-receipt-prefill="r2"/);
  assert.match(html, /No loss entry prefill: no transaction hash, no date/);
  assert.match(html, /data-role="receipt-form"/);
  assert.match(u.receiptHtml({items: []}), /No receipts read yet/);
});

test('prefill fills the loss form fields but never the basis', () => {
  const v = ui().receiptPrefill(rec());
  assert.strictEqual(v['l-tx'], HEX);
  assert.strictEqual(v['l-net'], 'tron');
  assert.strictEqual(v['l-amount'], '1500.5');
  assert.strictEqual(v['l-cur'], 'USD');
  assert.ok(!('l-basis' in v));
  assert.match(v['l-note'], /From receipt "Exchange <b>e-mail<\/b>" \(SHA-256 ffffffffffffffff…\); check on-chain/);
  assert.strictEqual(ui().receiptPrefill(rec({candidates: {suggested_loss_entry: null}})), null);
});
