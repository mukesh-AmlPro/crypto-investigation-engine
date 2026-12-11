'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;'), URLSearchParams, Number, String};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/orglists.js'), 'utf8'), ctx);
const ux = ctx.orgListsUx;
const item = {id: 'i1', list: 'blacklist', network: 'ethereum', address: '0xabc', reason: '<mule>', added_by: 'a@x', created_at: '2026-12-11T00:00'};

test('rows are escaped and show counts', () => {
  const html = ux.rowsHtml({items: [item], counts: {blacklist: 1, whitelist: 0}, can_edit: false});
  assert.match(html, /Blacklist: <b>1/);
  assert.match(html, /&lt;mule>/);
  assert.match(html, /b-bad/);
  assert.doesNotMatch(html, /data-ol-del/);
});

test('only editors see remove buttons', () => {
  assert.match(ux.rowsHtml({items: [item], counts: {}, can_edit: true}), /data-ol-del="i1">Remove/);
  assert.match(ux.rowsHtml({items: [], counts: {}, can_edit: true}), /No entries match/);
});
