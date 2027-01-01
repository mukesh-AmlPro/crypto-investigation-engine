'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ui = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/riskreviews.js'), 'utf8') + ';globalThis.riskReviewsUi',
  {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + ' || ' + r.flat().join(' | ')});
require('../../frontend/risk-history.js');
const {reviewBody} = globalThis.riskHistoryUi;
const bad = '<img src=x onerror=alert(1)>';

test('summary shows a share only when the server gives one, and hostile text stays text', () => {
  const out = ui.html({note: bad, versions: [
    {scope: 'wallet', methodology_version: bad, reviews: 6, judged_assessments: 5, agree: 4, too_high: 1, too_low: 0, disagreement_percent: 20, awaiting_second_review: 0, rejected: 1},
    {scope: 'transaction', methodology_version: 'tx-1', reviews: 1, judged_assessments: 0, agree: 0, too_high: 0, too_low: 0, disagreement_percent: null, why_no_share: 'Fewer than 5', awaiting_second_review: 1, rejected: 0}]},
  {items: [{id: bad, assessment_id: 'a1', scope: 'wallet', methodology_version: 'v', verdict: 'too_high', stored_band: 'High', proposed_band: 'Medium', reason: bad, reviewer: 'a@example.test', status: 'awaiting_second_review', you_can_decide: true}], has_more: true});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /20%/); assert.match(out, /Fewer than 5/);
  assert.match(out, /Too high: High → Medium/); assert.match(out, /Waits for a second person/);
  assert.match(out, /value="confirmed">Confirm/); assert.match(out, /Only the newest reviews/);
});

test('no decision form on your own proposal or a decided review', () => {
  const r = {id: 'r', assessment_id: 'a', scope: 'wallet', methodology_version: 'v', verdict: 'too_low', stored_band: 'Low', proposed_band: 'High', reason: 'TEST FIXTURE', reviewer: 'x', status: 'confirmed', decided_by: 'y@example.test', decision_note: 'ok', you_can_decide: false};
  const out = ui.itemHtml(r);
  assert.doesNotMatch(out, /<form/); assert.match(out, /Confirmed by y@example.test: ok/);
  assert.match(ui.itemHtml({...r, verdict: 'agree', status: 'recorded', decided_by: null}), /agrees with Low/);
});

test('empty summary points to where a review is made', () => {
  assert.match(ui.html({note: 'n', versions: []}, {items: []}), /No stored score has been reviewed yet/);
});

test('review body follows the same rules as the server', () => {
  const entry = {id: 'a1', band: 'High'}, why = 'TEST FIXTURE reason text';
  assert.deepEqual(reviewBody(entry, 'agree', 'Low', why).body, {assessment_id: 'a1', verdict: 'agree', reason: why});
  assert.deepEqual(reviewBody(entry, 'too_high', 'Medium', why).body, {assessment_id: 'a1', verdict: 'too_high', proposed_band: 'Medium', reason: why});
  assert.match(reviewBody(entry, 'too_high', 'Critical', why).error, /below High/);
  assert.match(reviewBody(entry, 'too_low', 'Medium', why).error, /above High/);
  assert.match(reviewBody(entry, 'too_low', '', why).error, /Name the band/);
  assert.match(reviewBody(entry, 'agree', '', 'short').error, /at least 10/);
  assert.match(reviewBody({id: 'a', band: 'Insufficient data'}, 'agree', '', why).error, /no band/);
  assert.match(reviewBody(entry, 'maybe', '', why).error, /Choose/);
});
