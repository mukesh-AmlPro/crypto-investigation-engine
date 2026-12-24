'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = name => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/', name), 'utf8');
const controls = {};
const handlers = {};
const document = {getElementById: id => controls[id] || null, addEventListener: (n, f) => { handlers[n] = f; }};
const ctx = {document};
vm.runInNewContext(read('customer-limits.js'), ctx);
const ui = ctx.customerLimitsUi;
const line = (field, label, value, source, extra = {}) => ({field, label, value, source, ...extra});

test('each limit shows its value and source, and text is escaped', () => {
  const html = ui.watchHtml({own: new Set(['alert_activity']), note: 'n', lines: [
    line('large_threshold', 'Large transfer, <USDT>', '100', 'customer', {customer: '<Acme>', version: 2}),
    line('alert_activity', 'Every new transfer', false, 'wallet', {not_used: 1}), line('alert_destinations', 'Exchange', true, 'default')]});
  assert.match(html, /&lt;USDT&gt;: <b>at 100<\/b> · from customer &lt;Acme&gt;, limits version 2/);
  assert.match(html, /<b>off<\/b> · from this wallet's own rule \(a customer limit exists and is not used\) <button/);
  assert.match(html, /<b>on<\/b> · from default/);
  assert.equal(html.match(/data-limit-release/g).length, 1);
});

test('untouched settings are left to the customer; edited ones become the wallet\'s own; release undoes it', () => {
  for (const id of ['mrThreshold', 'mrNewCp', 'mrActivity', 'mrDestinations', 'mrFlaggedHop', 'monLimits']) controls[id] = {value: '', checked: false, innerHTML: '', addEventListener() {}};
  ui.openRules({own_fields: ['alert_flagged_hop'], limits: [line('alert_activity', 'Every', true, 'customer', {customer: 'A', version: 1}),
    line('alert_flagged_hop', 'Hop', true, 'wallet'), line('large_threshold', 'Large', '5', 'customer', {customer: 'A', version: 1})]});
  assert.equal(controls.mrActivity.checked, true);
  assert.equal(controls.mrThreshold.value, '');
  assert.ok(!ui.inherit().includes('alert_flagged_hop'));
  ui.own('alert_activity');
  assert.ok(!ui.inherit().includes('alert_activity'));
  assert.match(controls.monLimits.innerHTML, /becomes this wallet's own rule when you save/);
  ui.release('alert_flagged_hop');
  assert.equal(controls.mrFlaggedHop.checked, false);
  assert.ok(ui.inherit().includes('alert_flagged_hop'));
});

test('the customer form reads amounts strictly and shows wallets with their own rule', () => {
  assert.equal(JSON.stringify(ui.parseAmounts(' USDT 100 \n\nBTC 0.5')), '{"USDT":"100","BTC":"0.5"}');
  assert.throws(() => ui.parseAmounts('USDT'), /one asset and one amount/);
  assert.throws(() => ui.parseAmounts('A 1\nA 2'), /twice/);
  const d = {limits: {version: 1, large_amounts: {'<b>': '1'}, alerts: {alert_activity: true}}, history: [], can_edit: true, max_assets: 20, note: '',
    alert_types: [{field: 'alert_activity', label: 'Every new transfer', default: false}], your_watches: [{network: 'bitcoin', address: '<w>', own: ['large_threshold']}]};
  const html = ui.customerHtml(d);
  assert.doesNotMatch(html, /<b>|<w>/);
  assert.match(html, /own rule wins for large transfers/);
  assert.match(html, /value="on" selected/);
  assert.doesNotMatch(ui.customerHtml({...d, can_edit: false}), /<form/);
});

test('the pages hold the boxes and saving sends what is left to the customer', () => {
  const page = read('index.html');
  for (const id of ['monLimits', 'cuLimits']) assert.match(page, new RegExp(`id="${id}"`));
  assert.match(read('monitoring.js'), /inherit: globalThis\.customerLimitsUi\?\.inherit\(\)/);
});
