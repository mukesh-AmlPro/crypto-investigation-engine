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

test('loss schedule keeps bases in separate columns, escapes text and lists reconciliation issues', () => {
  const html = ui().lossHtml({note: 'n', items: [
    {id: 'e1', occurred_on: '2026-11-01', basis: 'confirmed', amount: '10', asset: 'USDT', network: 'tron', tx_hash: 'ab', basis_note: '', reported_value: '10.00', reported_currency: 'USD'},
    {id: 'e2', occurred_on: '2026-11-02', basis: 'unknown', amount: null, asset: '<b>BTC</b>', network: '', tx_hash: '', basis_note: '<i>gap</i>', withdrawn_at: 't', withdraw_reason: 'dup'}],
    reconciliation: {by_asset: [{asset: 'USDT', network: 'tron', confirmed: '10', estimated: '0', unknown_count: 0}],
      reported_value_by_currency: {USD: {confirmed: '10.00', estimated: '0.00'}},
      issues: [{kind: 'transaction_not_linked', detail: 'Scheduled transaction is not linked', network: 'tron', tx_hash: 'ab'}]}});
  assert.match(html, /<th>Confirmed<\/th><th>Estimated<\/th><th>Unknown amounts<\/th>/);
  assert.match(html, /<td>USDT<\/td><td>tron<\/td><td>10<\/td><td>0<\/td><td>0<\/td>/);
  assert.match(html, /Client-reported values \(not AMLPro prices\): USD confirmed 10.00/);
  assert.match(html, /To reconcile/);
  assert.match(html, /&lt;b&gt;BTC&lt;\/b&gt;/);
  assert.match(html, /&lt;i&gt;gap&lt;\/i&gt;/);
  assert.doesNotMatch(html, /<i>gap<\/i>/);
  assert.match(html, /data-loss-withdraw="e1"/);
  assert.doesNotMatch(html, /data-loss-withdraw="e2"/);
  assert.match(html, /withdrawn: dup/);
});

test('empty loss schedule shows no table and the add form', () => {
  const html = ui().lossHtml({items: [], reconciliation: {by_asset: [], issues: [], reported_value_by_currency: {}}});
  assert.match(html, /No losses scheduled yet/);
  assert.doesNotMatch(html, /<table/);
  assert.match(html, /data-role="loss-form"/);
});

test('loss form body omits empty optional fields and upper-cases the currency', () => {
  const vals = {'l-date': '2026-11-01', 'l-basis': 'unknown', 'l-asset': 'BTC', 'l-note': 'missing', 'l-cur': 'usd', 'l-amount': ''};
  const body = ui().lossBody(r => vals[r] || '');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(body)), {occurred_on: '2026-11-01', basis: 'unknown', asset: 'BTC', basis_note: 'missing', reported_currency: 'USD'});
});

test('recovery outcomes keep frozen apart from returned and offer only open amounts to continue', () => {
  const html = ui().recoveryHtml({note: 'n', items: [
    {id: 'r1', occurred_on: '2026-11-05', stage: 'frozen', amount: '800', remaining: '400', asset: 'USDT', network: 'tron', evidence: '<b>letter</b>', next_stages: ['returned']},
    {id: 'r2', occurred_on: '2026-11-06', stage: 'returned', amount: '300', remaining: '300', asset: 'USDT', network: 'tron', evidence: 'x', next_stages: []}],
    summary: {issues: ['check <i>'], by_asset: [{asset: 'USDT', network: 'tron', confirmed_loss: '1000', frozen: '400', seized: '0', returned: '300', released: '100', recovered_percent: '30.0'}]}});
  assert.match(html, /<td>1000<\/td><td>400<\/td><td>0<\/td><td>300<\/td><td>100<\/td><td>30\.0%<\/td>/);
  assert.match(html, /Continues: Frozen 400 USDT/);
  assert.doesNotMatch(html, /Continues: Returned/);
  assert.match(html, /&lt;b&gt;letter/);
  assert.doesNotMatch(html, /<b>letter|check <i>/);
  const values = {'r-date': 'd', 'r-stage': 'returned', 'r-amount': '1', 'r-evidence': 'e', 'r-follows': 'r1'};
  assert.equal(JSON.stringify(ui().recoveryBody(r => values[r] || '')), JSON.stringify({occurred_on: 'd', stage: 'returned', amount: '1', evidence: 'e', follows: 'r1'}));
});
