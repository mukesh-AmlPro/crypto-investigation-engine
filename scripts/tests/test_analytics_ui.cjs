'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const src = fs.readFileSync(path.join(__dirname, '../../frontend/analytics.js'), 'utf8');
const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;'), Math, Number, Object, String, encodeURIComponent};
vm.runInNewContext(src, ctx);
const ux = ctx.analyticsUx;

test('bars keep outcome order, print values and escape labels', () => {
  const html = ux.bars({'No Direct Match Found': 3, 'Official Sanctions Match': 1, '<x>': 0}, ['Official Sanctions Match', 'No Direct Match Found'], 'none');
  assert.ok(html.indexOf('Official Sanctions Match') < html.indexOf('No Direct Match Found'));
  assert.match(html, /an-fill crit/);
  assert.match(html, /<b class="an-val">3<\/b>/);
  assert.match(ux.bars({}, null, 'Nothing here'), /Nothing here/);
  assert.match(ux.bars({'<b>': 2}, null, ''), /&lt;b>/);
});

test('daily chart has a tooltip per day and an empty state', () => {
  const series = [{date: '2026-12-10', wallet: 2, transaction: 1}, {date: '2026-12-11', wallet: 0, transaction: 0}];
  const html = ux.daily(series);
  assert.match(html, /title="2026-12-10: 3 search\(es\) \(2 wallet, 1 transaction\)"/);
  assert.match(ux.daily([{date: '2026-12-11', wallet: 0, transaction: 0}]), /No searches/);
});

test('tiles show change against the previous period', () => {
  const html = ux.tiles({totals: {searches: 20, screened: 5, flagged: 1, alerts: 0}, previous: {searches: 10, screened: 0, alerts: 0},
    alerts: {open_now: 2, median_hours_to_resolve: null}});
  assert.match(html, /▲ 100% vs previous/);
  assert.match(html, /Median time to resolve<\/span><b>—/);
});
