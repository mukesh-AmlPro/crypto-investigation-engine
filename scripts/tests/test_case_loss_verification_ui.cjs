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

const rec = {by_asset: [], issues: [], reported_value_by_currency: {}};

test('loss entries with a cited transaction offer an on-chain check and show the latest result escaped', () => {
  const html = ui().lossHtml({note: 'n', reconciliation: rec, items: [
    {id: 'e1', occurred_on: '2026-11-01', basis: 'confirmed', amount: '10', asset: 'USDT', network: 'tron', tx_hash: 'ab',
      verification: {outcome: 'inconsistent', source: '<b>RPC</b>', retrieved_at: '2026-12-24T00:00:00Z', created_by: 'a@example.test',
        checks: [{check: 'found', result: 'pass', detail: 'The source returned the transaction'},
                 {check: 'amount', result: 'fail', detail: 'No USDT transfer of 10 (transfers: <i>9</i>)'}]}},
    {id: 'e2', occurred_on: '2026-11-02', basis: 'estimated', amount: '5', asset: 'USDT', network: '', tx_hash: '', basis_note: 'statement'},
    {id: 'e3', occurred_on: '2026-11-03', basis: 'confirmed', amount: '1', asset: 'ETH', network: 'ethereum', tx_hash: '0xab'},
    {id: 'e4', occurred_on: '2026-11-03', basis: 'confirmed', amount: '1', asset: 'ETH', network: 'ethereum', tx_hash: '0xcd', withdrawn_at: 't', withdraw_reason: 'dup'}]});
  assert.match(html, /On-chain check: does not match/);
  assert.match(html, /data-loss-verify="e1">Check on-chain again</);
  assert.match(html, /data-loss-verify="e3">Check on-chain</);
  assert.doesNotMatch(html, /data-loss-verify="e2"/);   // no transaction cited
  assert.doesNotMatch(html, /data-loss-verify="e4"/);   // withdrawn
  assert.match(html, /✗ No USDT transfer of 10 \(transfers: &lt;i&gt;9&lt;\/i&gt;\)/);
  assert.match(html, /✓ The source returned the transaction/);
  assert.match(html, /&lt;b&gt;RPC&lt;\/b&gt;/);
  assert.doesNotMatch(html, /<b>RPC|<i>9/);
});

test('verification html is empty without a check and labels every outcome', () => {
  const u = ui();
  assert.strictEqual(u.lossVerificationHtml(null), '');
  for (const [o, label] of [['consistent', 'consistent'], ['partial', 'partly checked'], ['not_found', 'transaction not found'], ['unavailable', 'source unavailable']])
    assert.match(u.lossVerificationHtml({outcome: o, checks: []}), new RegExp('On-chain check: ' + label));
});
