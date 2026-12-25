'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/scoredrift.js'), 'utf8') + ';globalThis.scoreDriftHtml',
  {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')});
const bad = '<img src=x>';
test('rows, changes and hostile text', () => {
  const g = {month: bad, version: bad, wallets: 40, bands: {Low: 10, [bad]: 30}};
  const out = html({groups: [g, {...g}, {...g, change_points: {Low: -20.5, [bad]: 20.5}, large_change: true}], groups_omitted: 2, partial: true, note: bad, same_wallets: [{from_version: bad, to_version: 'v2', wallets: 3, same_band: 2, moved: [{from: bad, to: 'Low', wallets: 1}]}]});
  assert.doesNotMatch(out, /<img/); assert.match(out, /25%/); assert.match(out, /too few wallets/); assert.match(out, /Low -20.5/); assert.match(out, /1 from .* to Low/);
});
test('nothing stored', () => assert.match(html({groups: []}), /No wallet score is stored yet/));
