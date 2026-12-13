'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
require('../../frontend/screening-dispositions.js');

const ui = globalThis.screeningDispositions;

test('address disposition payload is subject-level and includes an authorized case reference only when supplied', () => {
  assert.deepEqual(ui.buildPayload(
    {network: 'ethereum', subject_type: 'address', subject_id: '0xabc'},
    {decision: 'confirm', rationale: '  Checked source evidence.  ', case_id: 'CASE-1'}
  ), {
    network: 'ethereum', subject_type: 'address', subject_id: '0xabc',
    decision: 'confirm', rationale: 'Checked source evidence.', case_id: 'CASE-1'
  });
});

test('transaction and alert dispositions accept only the documented subject types and decisions', () => {
  for (const subject_type of ['transaction', 'alert']) {
    assert.equal(ui.buildPayload(
      {network: 'bitcoin', subject_type, subject_id: 'subject-1'},
      {decision: 'escalate', rationale: 'Needs reviewer attention'}
    ).subject_type, subject_type);
  }
  assert.throws(() => ui.buildPayload(
    {network: 'bitcoin', subject_type: 'wallet', subject_id: 'a'},
    {decision: 'confirm', rationale: 'reason'}
  ), /required/);
  assert.throws(() => ui.buildPayload(
    {network: 'bitcoin', subject_type: 'address', subject_id: 'a'},
    {decision: 'delete', rationale: 'reason'}
  ), /required/);
});

test('required rationale rejects blank input and preserves no empty case link', () => {
  assert.throws(() => ui.buildPayload(
    {network: 'ethereum', subject_type: 'address', subject_id: '0xabc'},
    {decision: 'reject', rationale: '  ', case_id: '  '}
  ), /rationale are required/);
  assert.equal(Object.hasOwn(ui.buildPayload(
    {network: 'ethereum', subject_type: 'address', subject_id: '0xabc'},
    {decision: 'reject', rationale: 'Insufficient source support'}
  ), 'case_id'), false);
});

test('rationale length matches the API boundary at 2,000 characters', () => {
  const base = {network: 'ethereum', subject_type: 'address', subject_id: '0xabc'};
  assert.equal(ui.buildPayload(base, {decision: 'confirm', rationale: 'x'.repeat(2000)}).rationale.length, 2000);
  assert.throws(() => ui.buildPayload(base, {decision: 'confirm', rationale: 'x'.repeat(2001)}), /2,000 characters or fewer/);
});

test('history query uses exact server subject identity and explicit bounded page size', () => {
  assert.equal(ui.historyUrl({
    network: 'ethereum', subject_type: 'transaction', subject_id: '0x1&x'
  }), '/api/v1/intel/screen/dispositions?network=ethereum&subject_type=transaction&subject_id=0x1%26x&limit=100');
});

test('history rendering escapes server-controlled fields and handles empty results', () => {
  const html = ui.renderHistory([{
    created_at: '<script>x</script>', decision: 'confirm',
    rationale: '<img src=x onerror=alert(1)>', analyst_email: 'analyst@example.test', case_id: 'CASE-7'
  }]);
  assert.doesNotMatch(html, /<script>|<img/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /&lt;img/);
  assert.match(html, /analyst@example\.test/);
  assert.match(ui.renderHistory([]), /No analyst dispositions were returned/);
  assert.match(ui.renderHistory(null), /invalid response/);
});

test('rendered control requires rationale and explains records do not change screening results', () => {
  const html = ui.formMarkup({network: 'bitcoin', subject_type: 'address', subject_id: 'a'}, '');
  assert.match(html, /name="rationale" maxlength="4000" required/);
  assert.match(html, /append-only, subject-level review record/);
  assert.match(html, /does not alter sanctions facts, labels, alerts, or risk calculations/);
  assert.match(html, /Optional authorized case ID/);
  const alertHtml = ui.formMarkup({network: 'bitcoin', subject_type: 'alert', subject_id: 'id'}, 'CASE-1');
  assert.match(alertHtml, /Linked case: <b>CASE-1<\/b>/);
});
