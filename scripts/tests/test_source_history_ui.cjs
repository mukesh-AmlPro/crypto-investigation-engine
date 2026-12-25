'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/sourcehistory.js'), 'utf8') + ';globalThis.sourceHistoryHtml',
  {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')});
const bad = '<img src=x>', row = {kind: 'bundled', name: bad, at: bad, sha256: bad.repeat(4), entries: 1200, added: null, removed: 2, gone: false, published: bad};
test('versions, gone lists and hostile text', () => {
  const out = html({on: null, items: [row, {...row, gone: true, sha256: null}], more: 3, note: bad});
  assert.doesNotMatch(out, /<img/); assert.match(out, /1,200/); assert.match(out, /not known/); assert.match(out, /no longer used/); assert.match(out, /3 older versions/);
});
test('a day before the records is not answered', () => {
  const out = html({on: '2020-01-01', before_records: true, recorded_since: '2026-12-25T00:00:00', items: [], more: 0, note: ''});
  assert.match(out, /is not known/); assert.doesNotMatch(out, /In use at the end/);
});
