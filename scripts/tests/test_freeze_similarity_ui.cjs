'use strict';
const assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), test = require('node:test'), vm = require('node:vm');
const src = fs.readFileSync(path.join(__dirname, '../../frontend/freezesimilarity.js'), 'utf8'), model = JSON.parse(fs.readFileSync(path.join(__dirname, '../../backend/app/intel/freeze_similarity.json'), 'utf8'));
const ctx = {document: {getElementById: () => null}}; ctx.globalThis = ctx; vm.runInNewContext(src, ctx);
const {html, statusHtml} = ctx.freezeSimilarity, EVIL = '<img src=x onerror=alert(1)>';
const base = {state: 'marked', text: 'T', note: 'A lead to look at, not a finding.', source: 'S', measured: model.measured, measured_on: '2026-12-25', points: 2.5, limit: 1.05,
  for: [{signal: 'x', seen: true, points: 2.4}], against: [{signal: 'y', seen: false, points: -0.95}], payments_read: 9, all_payments_read: true, frozen_counterparties: [], frozen_counterparty_count: 0};

test('server values are escaped', () => {
  const c = {address: EVIL, frozen: EVIL, released: EVIL, received_from: 1, sent_to: 2, last_payment: EVIL};
  const out = html({...base, text: EVIL, note: EVIL, source: EVIL, for: [{signal: EVIL, seen: true, points: 1}], frozen_counterparties: [c], frozen_counterparty_count: 1,
    own_freeze: {frozen: EVIL, frozen_tx: EVIL, released: EVIL, destroyed: EVIL}});
  assert.doesNotMatch(out, /<img/);
});
test('reasons both ways, error rates and the limits are always shown', () => {
  const out = html(base);
  for (const x of ['speaks for it', 'speaks against it', 'marked by mistake', '27 of 80', '4 of 80', 'not a finding', 'Nobody checked']) assert.ok(out.includes(x), x);
  assert.doesNotMatch(out, /\bsafe\b|low risk|criminal/i);
});
test('a wallet that cannot be compared gets no points, a frozen one no comparison', () => {
  const none = html({...base, state: 'not_comparable', points: undefined, for: undefined, against: undefined});
  assert.match(none, /Cannot be compared/); assert.doesNotMatch(none, /points/);
  const own = html({state: 'already_frozen', text: 'T', note: 'n', source: 's', own_freeze: {frozen: '2026-01-01', frozen_tx: 'ab'}});
  assert.match(own, /Frozen on 2026-01-01/); assert.doesNotMatch(own, /marked by mistake/);
});
test('the list state says what was never read and why', () => {
  const row = {network: 'ethereum', token: 'USDC', issuer: 'Circle', frozen: 0, released: 0, destroyed: 0, since: null, newest_event: null, last_read: null, last_error: EVIL};
  const out = statusHtml({sources: [row, {...row, network: 'tron', frozen: 9753, last_error: null}], note: EVIL});
  assert.doesNotMatch(out, /<img/); assert.match(out, /not read yet/); assert.match(out, /Last try failed/); assert.match(out, /9,753/); assert.match(out, /copy that came with the app/);
});
