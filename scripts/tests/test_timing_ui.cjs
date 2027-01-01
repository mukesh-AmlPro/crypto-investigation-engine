'use strict';
// S3.18.02: timing workbench on the wallet page. Synthetic fixtures only.
const assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), test = require('node:test');
const src = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const fn = src.slice(src.indexOf('function timingHtml('), src.indexOf("document.addEventListener('change', ev => {\n  if (ev.target && ev.target.name === 'timingGrain'"));
const ctx = {esc}; vm.createContext(ctx); vm.runInContext(fn + ';globalThis.timingHtml = timingHtml;', ctx);
const grid = n => ({weekdays: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], hours: [...Array(24).keys()], counts: [...Array(7)].map((_, i) => [...Array(24)].map((_, h) => i === 0 && h === 0 ? n : 0)), denominator: n});
const gaps = (extra = {}) => ({events: 3, gaps: 2, min: 30, max: 7200, mean: 3615, median: 3615, p90: 7200, first_activity: '2027-01-04T00:00:00+00:00', last_activity: '2027-01-04T02:00:30+00:00', not_available: null, ...extra});
const data = {methodology: 'timing-1', note: 'A zero means no event in this sample.', transfer: {grid: grid(3), gaps: gaps()}, transaction: {grid: grid(2), gaps: gaps({events: 1, gaps: 0, min: null, max: null, mean: null, median: null, p90: null, not_available: 'Fewer than two events, so there is no gap to measure.'})}};

test('per transfer shows the 7×24 grid, its denominator and the gap statistics', () => {
  const h = ctx.timingHtml(data, 'transfer');
  assert.match(h, /Timing \(UTC\), 3 transfers/); assert.match(h, /value="transfer" checked/); assert.match(h, /of 3\)/);
  assert.equal((h.match(/<th scope="row">/g) || []).length, 7); assert.equal((h.match(/<th scope="col">/g) || []).length, 25);
  assert.match(h, /shortest 30 s, median 1.0 h, mean 1.0 h, 90% within 2.0 h, longest 2.0 h/);
});
test('per transaction is a separate count, and one event says not available instead of 0', () => {
  const h = ctx.timingHtml(data, 'transaction');
  assert.match(h, /2 transactions/); assert.match(h, /value="transaction" checked/); assert.match(h, /shortest not available, median not available/);
  assert.match(h, /Fewer than two events/); assert.doesNotMatch(h, /shortest 0 s/);
});
test('text from the answer is escaped', () => {
  const bad = '<img src=x onerror=1>';
  assert.doesNotMatch(ctx.timingHtml({...data, note: bad, transfer: {...data.transfer, grid: {...data.transfer.grid, weekdays: [bad, 'b', 'c', 'd', 'e', 'f', 'g']}}}, 'transfer'), /<img/);
});
