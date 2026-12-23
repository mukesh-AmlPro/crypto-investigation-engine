'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const src = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/case-members.js'), 'utf8');

test('the queue names the service, its reasons and the next step, escaped; nothing shows when it is empty', () => {
  const at = src.indexOf('  function queueHtml'), ctx = {esc: s => String(s).replace(/</g, '&lt;')};
  vm.runInNewContext(src.slice(at, src.indexOf('  function preservationHtml')), ctx);
  assert.equal(ctx.queueHtml(null), '');
  assert.equal(ctx.queueHtml({items: []}), '');
  const html = ctx.queueHtml({note: 'An order of work', items: [{service: '<img>', network: 'tron', reference: 'T1', exhibit: null, reasons: ['a', 'b'], label_classification: 'COMMUNITY LABEL', next_step: 'Draft'}]});
  assert.match(html, /&lt;img>.*a; b\. Label: COMMUNITY LABEL\. Draft\./);
});
