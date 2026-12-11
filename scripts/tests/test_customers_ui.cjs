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
