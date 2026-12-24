'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/wallettime.js'), 'utf8') + ';globalThis.walletTimeHtml',
  {escapeHtml: esc, fmtTime: t => t, addrLink: (n, a) => esc(a), table: (h, rows) => rows.flat().join(' ')});
const bad = '<img src=x>';
const row = {address: bad, phase: 'new', first_at: 'a', last_at: 'b', in_count: 1, out_count: 0, started_with: bad, longest_pause_days: 1};

test('shows phases, a partial history and why nothing was compared', () => {
  const out = html({network: 'bitcoin', time_view: {available: true, from: 'f', to: 't', complete_history: false, note: bad,
    relationships: {counts: {new: 1}, items: [row], omitted: 3, warning: 'Only part'}, baseline: {available: false, reason: bad}}});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /1 new/); assert.match(out, /1 day\b/); assert.match(out, /3 more addresses/); assert.match(out, /Only part/); assert.match(out, /Not enough history/);
});
test('names clear changes', () => {
  const m = {transfers: 1, per_day: 1, addresses: 1, sent_share: 0.5, new_address_share: 1};
  const out = html({network: 'bitcoin', time_view: {available: true, complete_history: true, note: 'n', relationships: {counts: {}, items: [], omitted: 0},
    baseline: {available: true, before: m, now: m, changes: [{what: 'usual (median) amount', before: '1', now: '50', unit: bad, times: '50.0', direction: 'higher'}]}}});
  assert.match(out, /1 before, 50 now \(50\.0 times higher\)/);
  assert.doesNotMatch(out, /<img|partly read/);
});
test('older saved results without this view show nothing', () => assert.equal(html({}), ''));
