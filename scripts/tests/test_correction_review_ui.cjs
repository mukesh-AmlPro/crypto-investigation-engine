'use strict';
// S12.11: the Super Admin review screen for public attribution correction reports. SYNTHETIC TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = {escapeHtml: esc, fmtTime: t => t, document: {addEventListener() {}}, window: {addEventListener() {}}, setInterval: () => 0, clearInterval() {}};
ctx.globalThis = ctx;
vm.runInNewContext(read('correction-review.js'), ctx);
const html = ctx.correctionsHtml;
const report = (more = {}) => ({id: 'COR-20270101-AAAAAA', status: 'new', created_at: '2027-01-01T06:00:00Z', network: 'ethereum',
  address: '0x' + 'ab'.repeat(20), shown_label: 'Example label', reason: 'other', explanation: 'QA fixture explanation', evidence_urls: '',
  current_labels: [{label: 'Example label', classification: 'PUBLICLY REPORTED', source: 'Fixture pack'}], ...more});

test('a waiting report shows its facts, current labels and the accept and reject buttons', () => {
  const out = html({items: [report()]}, 'new');
  assert.match(out, /COR-20270101-AAAAAA/);
  assert.match(out, /Current labels: Example label \(PUBLICLY REPORTED, Fixture pack\)/);
  assert.match(out, /data-cor-decide="accept" data-cor-ref="COR-20270101-AAAAAA">Accept</);
  assert.match(out, /data-cor-decide="reject" data-cor-ref="COR-20270101-AAAAAA">Reject</);
  assert.match(out, /Accepting changes no label by itself/);
  assert.match(out, /<option value="new" selected>Waiting for review<\/option>/);
});

test('a decided report shows who decided and no buttons', () => {
  const out = html({items: [report({status: 'rejected', reviewed_by: 'admin@example.test', reviewed_at: '2027-01-01T07:00:00Z', review_note: 'QA test'})]}, 'all');
  assert.match(out, /Reviewed by admin@example.test 2027-01-01T07:00:00Z: QA test\./);
  assert.doesNotMatch(out, /data-cor-decide/);
});

test('empty lists say so, and everything from the public form is escaped', () => {
  assert.match(html({items: []}, 'new'), /No report is waiting for review\./);
  assert.match(html({items: []}, 'rejected'), /No report in this list\./);
  const evil = '<img src=x onerror=alert(1)>';
  const out = html({items: [report({explanation: evil, shown_label: evil, evidence_urls: evil, address: evil, current_labels: [{label: evil, classification: evil, source: evil}]})]}, 'new');
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /&lt;img src=x onerror=alert\(1\)&gt;/);
});

test('the screen is loaded once, only for the Super Admin, and calls the existing review API', () => {
  assert.equal(read('index.html').split('src="correction-review.js"').length, 2);
  const src = read('correction-review.js');
  assert.match(src, /u\.role !== 'super_admin'/);
  assert.match(src, /\/api\/v1\/admin\/attribution-corrections\?status=/);
  assert.match(src, /\/api\/v1\/admin\/attribution-corrections\/' \+ encodeURIComponent\(ref\) \+ '\/review'/);
});
