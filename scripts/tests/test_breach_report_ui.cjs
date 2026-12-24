'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = name => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/', name), 'utf8');
const ctx = {};
vm.runInNewContext(read('breach-report.js'), ctx);
const ui = ctx.breachReportUi;
const breach = {kind_label: 'Screening rule', rule: '<img>', rule_version: 2, version_note: '', happened_at: '2026-01-02T03:04:05', network: 'bitcoin', address: '<a>', evidence: ['<i>'],
  record: 'r', open: true, open_reason: 'no decision recorded', decision: null};
const report = extra => ({statement: 'No breach found in what was looked at: 3 screenings.', missing: [], breaches: [], shown: 0, total: 0, looked_at: [{what: 'screenings', count: 3}], limitations: ['L'], ...extra});

test('an empty report says what was looked at and what is missing', () => {
  const html = ui.html(report({missing: ['2 <gaps>']}));
  assert.match(html, /No breach found in what was looked at/);
  assert.match(html, /3 screenings/);
  assert.match(html, /2 &lt;gaps&gt;/);
});

test('a breach shows rule, version, evidence, decision and open state, escaped', () => {
  const html = ui.html(report({breaches: [breach, {...breach, open: false, decision: {decision: 'Reject', by: '<x>', at: '2026-01-03T00:00:00', reason: 'why'}}], shown: 2, total: 9}));
  assert.doesNotMatch(html, /<img>|<a>|<i>|<x>/);
  assert.match(html, /Open: no decision recorded/);
  assert.match(html, /version 2 · 2026-01-02 03:04 UTC/);
  assert.match(html, /Decided: Reject, by &lt;x&gt;, 2026-01-03 00:00 UTC\. why/);
  assert.match(html, /Showing 2 of 9/);
});

test('only a real period makes a request', () => {
  assert.equal(ui.path('2026-01-02', '2026-01-01'), null);
  assert.equal(ui.path('', '2026-01-01'), null);
  assert.equal(ui.path('2026-01-01', '2026-01-31', 'csv'), '/api/v1/breach-report/export?from=2026-01-01&to=2026-01-31&format=csv');
  for (const id of ['brForm', 'brFrom', 'brTo', 'brMsg', 'brOut']) assert.match(read('index.html'), new RegExp(`id="${id}"`));
});
