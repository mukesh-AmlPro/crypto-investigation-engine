'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');

function load(file, start, end, context) {
  const src = readFileSync(join(__dirname, '../../frontend', file), 'utf8');
  vm.runInNewContext(src.slice(src.indexOf(start), src.indexOf(end, src.indexOf(start))), context);
  return context;
}

test('declining cancellation leaves Pro intact and retry requires confirmation', async () => {
  const button = {dataset: {userPlanSave: 'user/1'}, disabled: false};
  const select = {value: 'free', options: [{value: 'pro', defaultSelected: true}]};
  const calls = [], prompts = [];
  const {saveUserPlan} = load('controlcentre.js', 'async function saveUserPlan', 'document.addEventListener', {
    document: {querySelector: () => select}, CSS: {escape: String},
    confirm: msg => prompts.push(msg) === 2, api: (...args) => calls.push(args),
    notify() {}, loadPlans() {}
  });
  const save = () => saveUserPlan({target: {closest: () => button}});
  await save();
  assert.match(prompts[0], /immediately disables exports.*exported/);
  assert.equal(calls.length, 0);
  assert.equal(button.disabled, false);
  await save();
  assert.equal(prompts.length, 2);
  assert.equal(calls[0][0], '/api/v1/admin/entitlements/users/user%2F1');
  assert.equal(calls[0][1].method, 'PUT');
  assert.deepEqual(JSON.parse(calls[0][1].body), {plan: 'free'});
  select.value = 'pro';
  await save();
  assert.equal(prompts.length, 2);
  assert.equal(calls.length, 2);
});

test('plan refresh shows export instructions only for Pro investigators', async () => {
  const panel = {}, data = {plan: 'pro', usage: {wallet_searches: {}, transaction_searches: {}},
    capabilities: {downloads_and_reports: true}};
  const {refreshEntitlements} = load('app.js', 'async function refreshEntitlements', 'async function refreshMfaStatus', {
    signedInUser: {id: 'u1'}, monthlyValueStatement: () => '', api: async () => data, $: () => panel, escapeHtml: String, markDownloadButtons() {}
  });
  await refreshEntitlements();
  assert.match(panel.innerHTML, /cancel Pro.*administrator.*Export.*PDF or JSON.*immediately/);
  data.unlimited = true;
  await refreshEntitlements();
  assert.doesNotMatch(panel.innerHTML, /cancel Pro/);
  data.unlimited = false;
  data.plan = 'free';
  data.capabilities.downloads_and_reports = false;
  await refreshEntitlements();
  assert.doesNotMatch(panel.innerHTML, /cancel Pro/);
  assert.match(panel.innerHTML, /part of the Pro plan/);
});
