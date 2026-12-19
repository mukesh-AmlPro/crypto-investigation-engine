'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;'), Number, String};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/customers.js'), 'utf8'), ctx);
const ux = ctx.customersUx;

test('list escapes names and shows the worst result', () => {
  const html = ux.listHtml([{id: 'CUS-1', name: '<Acme>', reference: '', address_count: 2, unscreened: 1, networks: ['bitcoin'], overall_status: 'High-Risk Exposure'}]);
  assert.match(html, /&lt;Acme>/);
  assert.match(html, /b-bad">High-Risk Exposure/);
  assert.match(html, /1 not screened/);
  assert.match(ux.listHtml([]), /No customers yet/);
});

test('badges distinguish not screened, clean and suspicious', () => {
  assert.match(ux.badge(null), /Not screened/);
  assert.match(ux.badge('No Direct Match Found'), /b-ok/);
  assert.match(ux.badge('Suspicious / Under Review'), /b-warn/);
});

test('remove buttons only for editors', () => {
  const p = {addresses: [{id: 'a1', network: 'bitcoin', address: 'bc1q', label: '', last_status: null}], can_edit: false};
  assert.doesNotMatch(ux.addrsHtml(p), /data-cu-rm/);
  assert.match(ux.addrsHtml({...p, can_edit: true}), /data-cu-rm="a1"/);
});

test('consolidated risk shows result, coverage gaps, drivers, transfers and escapes text', () => {
  const html = ux.riskHtml({
    consolidated_result: 'Insufficient Data', rule: 'Most serious first.', note: 'Not proof, not a score.',
    coverage: {addresses: 2, screened: 1, not_screened: 1, transactions_not_read: 0, out_of_date: 0, stale_after_days: 30, complete: false},
    decisions: {total: 1, awaiting_approval: 1, open: 0},
    drivers: [{kind: 'address', network: 'bitcoin', address: '<bc1>', status: null, gaps: ['not_screened'], reasons: []}],
    transfers: [{kind: 'deposit', network: 'ethereum', address: '0xab', status: 'No Direct Match Found', review_required: false,
      decision: {decision_label: 'Hold for more information', state: 'awaiting_approval'}}],
    needs_attention: ['1 address(es) not screened.']});
  assert.match(html, /Consolidated result/);
  assert.match(html, /1 of 2 screened · 1 not screened/);
  assert.match(html, /&lt;bc1>/);
  assert.doesNotMatch(html, /<bc1>/);
  assert.match(html, /not screened\)/);
  assert.match(html, /No review asked \(not clearance\)/);
  assert.match(html, /Hold for more information <span class="hint">\(awaiting approval\)/);
  assert.match(html, /1 address\(es\) not screened\./);
  assert.match(html, /Not proof, not a score\./);
  assert.equal(ux.riskHtml(null), '');
});

test('consolidated risk with no addresses never shows a clean result', () => {
  const html = ux.riskHtml({consolidated_result: null, rule: '', note: '', drivers: [], transfers: [], needs_attention: [],
    coverage: {addresses: 0, screened: 0, not_screened: 0, transactions_not_read: 0, out_of_date: 0, stale_after_days: 30, complete: false}, decisions: {}});
  assert.match(html, /No addresses/);
  assert.doesNotMatch(html, /b-ok/);
});

test('consolidated risk shows the policy outcome and never calls no action clearance', () => {
  const base = {consolidated_result: 'No Direct Match Found', rule: '', note: '', drivers: [], transfers: [], needs_attention: [], decisions: {},
    coverage: {addresses: 1, screened: 1, not_screened: 0, transactions_not_read: 0, out_of_date: 0, stale_after_days: 7, complete: true}};
  const html = ux.riskHtml({...base, policy: {version: 2, is_default: false}, policy_outcome: {action: 'none', why: '<ok>'}});
  assert.match(html, /Policy v2/);
  assert.match(html, /No action required \(not clearance\)/);
  assert.match(html, /&lt;ok>/);
  assert.match(ux.riskHtml({...base, policy: {is_default: true}, policy_outcome: {action: 'hold', why: ''}}), /Policy \(default\)[\s\S]*b-bad">Hold for review/);
});

test('policy panel: form only for editors, history and rationale escaped', () => {
  const d = {policy: {version: 1, is_default: false, rescreen_days: 7, hold_from: 'High-Risk Exposure', insufficient_action: 'hold',
    rationale: '<why>', updated_by: 'a@example.test', updated_at: '2026-12-19T10:00:00'},
    history: [{version: 1, rescreen_days: 7, hold_from: 'High-Risk Exposure', insufficient_action: 'hold', rationale: '<why>', updated_by: 'a', updated_at: ''}],
    options: {rescreen_days: {min: 1, max: 30}, hold_from: ['Official Sanctions Match', 'High-Risk Exposure'], insufficient_action: ['review', 'hold']},
    can_edit: true, note: 'Only adds attention.'};
  const html = ux.policyHtml(d);
  assert.match(html, /Version 1/);
  assert.match(html, /id="cuPolicyForm"/);
  assert.match(html, /max="30"/);
  assert.match(html, /value="High-Risk Exposure" selected/);
  assert.doesNotMatch(html, /<why>/);
  assert.match(html, /Version history/);
  const ro = ux.policyHtml({...d, can_edit: false, history: [], policy: {...d.policy, is_default: true, version: 0}});
  assert.doesNotMatch(ro, /cuPolicyForm/);
  assert.match(ro, /Default/);
  assert.equal(ux.policyHtml(null), '');
});
