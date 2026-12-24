'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/monitor-custom-rules.js'), 'utf8');
const ctx = {};
vm.runInNewContext(source, ctx);
const ui = ctx.customRulesUi;
const same = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));
const groups = [[{field: 'direction', value: 'out'}, {field: 'amount', op: 'at_least', value: '5'}], [{field: 'label', value: 'exchange'}, {field: 'new_counterparty', value: false}], [{field: 'asset', value: 'USDT'}]];

test('groups survive a round trip through the form rows', () => {
  same(ui.toGroups(ui.toRows(groups)), groups);
  assert.equal(ui.sentence(ui.toRows(groups)), 'outgoing AND amount at least 5 OR other address labelled exchange AND known counterparty OR asset (symbol or contract) USDT');
});

test('the form escapes text and stops at the limit', () => {
  const rule = {name: '"><img>', enabled: true, rows: ui.toRows(groups)};
  const html = ui.html({rules: [rule], cats: ['exchange'], max: 1, message: '<b>'});
  assert.doesNotMatch(html, /<img>|<b>/);
  assert.doesNotMatch(html, /data-do="add-rule"/);
  assert.match(html, /Alerts when: outgoing AND/);
  assert.match(ui.html({rules: [], cats: [], max: 10}), /data-do="add-rule"/);
});

test('opening, editing and saving sends the shown rules; an older wallet cannot overwrite a newer one', async () => {
  const calls = []; let slow;
  ctx.api = (url, opt) => { calls.push([url, opt]); if (url.includes('/slow/')) return new Promise(r => { slow = () => r({rules: [], categories: [], max_rules: 10}); });
    return Promise.resolve(opt ? {rules: JSON.parse(opt.body).rules} : {rules: [{name: 'Big', enabled: true, groups: [groups[0]]}], categories: ['exchange'], max_rules: 10}); };
  const box = {innerHTML: '', querySelector: () => ({})};
  const first = ui.open('slow', box);
  await ui.open('w1', box);
  const shown = box.innerHTML;
  slow(); await first;
  assert.equal(box.innerHTML, shown);
  await box.onclick({target: {closest: s => s === '[data-do]' ? {dataset: {do: 'save'}, closest: () => null} : null}});
  same(JSON.parse(calls.at(-1)[1].body), {rules: [{name: 'Big', enabled: true, groups: [groups[0]]}]});
  assert.match(box.innerHTML, /Saved\./);
});
