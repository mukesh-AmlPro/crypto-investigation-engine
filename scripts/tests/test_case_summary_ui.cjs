'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/casesummary.js'), 'utf8') + ';globalThis.caseSummaryHtml', {document: {addEventListener() {}}, escapeHtml: esc});
const bad = '</textarea><img src=x>', v = {version: 2, text: bad, written_by: bad, written_at: bad}, d = {current: null, versions: [], starting_text: bad, note: bad, gap: bad, max_length: 8000};
test('starting text, saved text and versions stay text', () => {
  assert.doesNotMatch(html(d), /<img/); assert.match(html(d), /has no summary now/);
  const out = html({...d, current: v, versions: [v, {...v, version: 1, text: ''}]});
  assert.doesNotMatch(out, /<img/); assert.match(out, /Earlier versions \(1\)/); assert.match(out, /Taken out of the report/);
});
