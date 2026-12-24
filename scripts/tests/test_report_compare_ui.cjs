'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;')};
vm.runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/report-compare.js'), 'utf8'), ctx);
const ux = ctx.reportCompareUx;
const file = v => ({report_id: 'R', generated_at: 'd', verdict: v});
const base = {document_type: 'case report', subject: 'case C1', earlier: file('authentic'), later: file('unsigned_consistent'), warnings: ['w'], identical: false, total_changes: 900,
  by_section: {wallets: 1}, changes: [{section: 'final_decision', path: '<b>', change: 'changed', before: 'a', after: null}], truncated: true, note: 'n'};

test('comparison shows both files, warnings, escaped changes and the cap', () => {
  const html = ux.html(base);
  assert.match(html, /Signed by AMLPro/); assert.match(html, /Not signed/); assert.match(html, /900 differences/);
  assert.match(html, /final decision/); assert.match(html, /&lt;b>/); assert.doesNotMatch(html, /<td><b>/);
  assert.match(html, /Only the first 1 differences/);
  assert.match(ux.html({...base, identical: true, changes: []}), /No differences in content/);
});

test('a missing, large or non-JSON file gives a clear message', async () => {
  await assert.rejects(ux.read({files: []}, 'earlier'), /Choose the earlier report/);
  await assert.rejects(ux.read({files: [{size: 9e6}]}, 'later'), /larger than 5 MB/);
  await assert.rejects(ux.read({files: [{size: 1, text: async () => '%PDF'}]}, 'later'), /not PDF/);
});
