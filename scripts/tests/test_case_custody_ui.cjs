'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/casecustody.js'), 'utf8') + ';globalThis.caseCustodyHtml',
  {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')});
const bad = '<img src=x>', event = {at: bad, kind: 'left', label: bad, by: bad, role: bad, file: bad, details: {sha256: bad}, audit_entry_hash: bad};
const d = {events: [event, {...event, kind: 'received', label: 'CAME IN'}], counts: [{kind: 'left', name: bad, count: 1}, {kind: 'received', name: 'In', count: 1}, {kind: 'read', name: 'Unused', count: 0}], truncated: true, limit: 2, limitations: [bad]};
test('hostile text stays text, limits are said, one kind can be chosen', () => {
  const out = html(d);
  assert.doesNotMatch(out, /<img/); assert.match(out, /first 2 entries/); assert.match(out, /CAME IN/); assert.doesNotMatch(out, /Unused/);
  assert.doesNotMatch(html(d, 'left'), /CAME IN/); assert.match(html({...d, events: []}), /Nothing is recorded/);
});
