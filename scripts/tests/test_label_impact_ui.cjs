'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/labelimpact.js'), 'utf8') + ';globalThis.labelImpactHtml',
  {document: {addEventListener() {}}, escapeHtml: esc, netName: n => esc(n), addrLink: (n, a) => esc(a), txLink: (n, a) => esc(a), table: (h, r) => h.join(' | ') + r.flat().join(' | ')});
const bad = '<img src=x>', label = {text: bad, category: bad, active: true, review_status: 'approved'};
const base = {status: 'correction_required', decided_at: '2026-01-02T00:00:00', network: bad, label, wallets: [], wallet_count: 0, not_checked_since: 0, screenings: [], cases: [], partial: false, note: bad};
test('a decided correction with the label still in use is said plainly', () => {
  const out = html(base);
  assert.match(out, /still in use/); assert.match(out, /No stored assessment/); assert.doesNotMatch(out, /<img/);
  assert.match(html({...base, label: {...label, active: false}}), /no longer in use/);
});
test('before and after, hostile text and missing results', () => {
  const w = {scope: 'wallet', network: bad, address: bad, same_wallet: true, before: {band: bad, score: 61.25, at: '2026-01-01T10:00:00', names_label: true}, after: null};
  const out = html({...base, partial: true, wallets: [w], wallet_count: 1, not_checked_since: 1, screenings: [{network: 'a', address: bad, status: bad, at: '2026-01-01T10:00:00', email: null, since_decision: false}], cases: [{id: bad, title: bad, status: bad}]});
  assert.doesNotMatch(out, /<img/); assert.match(out, /1 not checked since the decision/); assert.match(out, /names the label/); assert.match(out, />none</); assert.match(out, /Unknown user/); assert.match(out, /before the decision/);
  assert.doesNotMatch(html({...base, status: 'new', decided_at: null, wallets: [w], wallet_count: 1}), /after it/);
});
