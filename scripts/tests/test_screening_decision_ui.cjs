'use strict';
// S7.21.08/.09: decisions on saved screenings and four-eyes approvals. All data is TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const SID = '0123abcd-0000-4000-8000-000000000001';
const DID = '0123abcd-0000-4000-8000-000000000002';
const escapeHtml = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function el(extra = {}) {
  return {textContent: '', className: '', disabled: false, value: '', innerHTML: '', on: {},
    addEventListener(n, f) { this.on[n] = f; }, getAttribute() { return DID; }, ...extra};
}

function host() {
  const parts = {};
  return {parts, innerHTML: '', querySelector(sel) { return parts[sel.replace(/[[\]"]/g, '')] ||= el(); }};
}

function load(api) {
  const ctx = {api, escapeHtml};
  vm.runInNewContext(read('screening-decision.js'), ctx);
  return ctx.screeningDecision;
}

test('payload needs a saved screening, a known decision and a reason; approver is optional', () => {
  const ux = load();
  const s = {kind: 'deposit', screening_id: SID};
  assert.deepEqual({...ux.payload(s, 'hold', '  TEST FIXTURE reason ', '')},
    {kind: 'deposit', screening_id: SID, decision: 'hold', rationale: 'TEST FIXTURE reason'});
  assert.equal(ux.payload(s, 'accept_risk', 'r', ' b@example.test ').approver_email, 'b@example.test');
  assert.equal(ux.payload(s, 'release_funds', 'r'), null);
  assert.equal(ux.payload(s, 'hold', '   '), null);
  assert.equal(ux.payload({kind: 'alert', screening_id: SID}, 'hold', 'r'), null);
  assert.equal(ux.payload({kind: 'address', screening_id: '../x'}, 'hold', 'r'), null);
});

test('history and awaiting lists escape server text and never show an unknown state as approved', () => {
  const ux = load();
  const item = {id: DID, kind: 'address', network: 'bitcoin', decision_label: 'Reject', state: 'something_new',
    analyst: '<b>a@example.test</b>', recorded_at: '2026-12-19', rationale: '<img src=x onerror=alert(1)>',
    screening_result: 'Official Sanctions Match', screening_sha256: 'ab'};
  const h = ux.historyHtml([item]);
  assert.doesNotMatch(h, /<img|<b>/);
  assert.match(h, /Unknown state/);
  assert.doesNotMatch(h, /Approved/);
  assert.match(ux.historyHtml([]), /No decision recorded/);
  const a = ux.awaitingHtml([item]);
  assert.doesNotMatch(a, /<img/);
  assert.match(a, /Approve/);
  assert.match(a, /Decline/);
  assert.match(ux.awaitingHtml([]), /No decisions are waiting/);
});

test('recording a decision posts to the server and shows its answer or error', async () => {
  const calls = [];
  let fail = null;
  const ux = load(async (url, opts) => {
    calls.push([url, opts]);
    if (fail && opts) throw new Error(fail);
    return opts ? {decision_label: 'Hold for more information', state: 'recorded'} : {items: []};
  });
  const h = host();
  ux.mount(h, {kind: 'address', screening_id: SID});
  assert.match(h.innerHTML, /Record decision/);
  h.querySelector('[data-sdec-decision]').value = 'hold';
  h.querySelector('[data-sdec-rationale]').value = '';
  await h.parts['data-sdec-save'].on.click();
  assert.match(h.parts['data-sdec-msg'].textContent, /reason/);
  h.querySelector('[data-sdec-rationale]').value = 'TEST FIXTURE reason';
  await h.parts['data-sdec-save'].on.click();
  const post = calls.find(([, o]) => o);
  assert.equal(post[0], '/api/v1/intel/screen/decisions');
  assert.deepEqual(JSON.parse(post[1].body), {kind: 'address', screening_id: SID, decision: 'hold',
    rationale: 'TEST FIXTURE reason'});
  assert.match(h.parts['data-sdec-msg'].textContent, /Recorded \(no second approval\)/);
  fail = 'Accepting risk ... needs approval by a second person in your organisation. Name the approver.';
  await h.parts['data-sdec-save'].on.click();
  assert.equal(h.parts['data-sdec-msg'].textContent, fail);
  assert.equal(h.parts['data-sdec-save'].disabled, false);
});

test('the page loads the script and has the approvals card', () => {
  const html = read('index.html');
  assert.ok(html.indexOf('screening-decision.js') > -1);
  assert.match(html, /id="sdAwaiting"/);
  assert.match(read('screening-report.js'), /screeningDecision\?\.mount/);
});
