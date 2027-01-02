'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const start = source.indexOf('function recordReconciliationHtml(r)');
const end = source.indexOf('\nfunction renderTraceTables(t)', start);
assert.ok(start >= 0 && end > start, 'record reconciliation renderer should exist');
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const table = (headers, rows) => `<table><thead>${headers.map(x => `<th>${x}</th>`).join('')}</thead><tbody>${rows.map(row => `<tr>${row.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
const ctx = {esc, table};
vm.runInNewContext(source.slice(start, end) + '\nthis.recordReconciliationHtml = recordReconciliationHtml;', ctx);

test('returned record reconciliation displays balanced row counts and escapes provider note', () => {
  const html = ctx.recordReconciliationHtml({complete:true,provider_records_returned:9,non_object_records_skipped:1,
    overlapping_page_duplicates_removed:1,malformed_direction_records:1,direction_filtered_records:1,
    asset_filtered_records:1,amount_filtered_records:1,date_filtered_records:1,endpoint_filtered_records:1,
    cross_history_duplicates_suppressed:0,movement_records_included:1,included_records_missing_transaction_hash:0,
    reconciled_records:9,unaccounted_records:0,note:'Fetched rows only; <no> proof of chain completeness.'});
  assert.match(html, /Returned rows reconciled/);
  assert.match(html, /Provider records returned/);
  assert.match(html, /Unaccounted returned rows/);
  assert.match(html, /Fetched rows only; &lt;no&gt; proof/);
});

test('transfers that left before the money arrived are named, and an older saved trace says that the count is not there', () => {
  assert.match(ctx.recordReconciliationHtml({complete:true,time_order_records:4}), /before the traced money arrived<\/td><td>4</);
  assert.match(ctx.recordReconciliationHtml({complete:true}), /before the traced money arrived<\/td><td>Unavailable</);
});

test('saved trace without reconciliation metadata gets an explicit unavailable state', () => {
  assert.match(ctx.recordReconciliationHtml(null), /metadata is unavailable/);
});

test('incomplete reconciliation is never displayed as balanced', () => {
  const html = ctx.recordReconciliationHtml({complete:false,provider_records_returned:2,
    reconciled_records:1,unaccounted_records:1,note:'incomplete'});
  assert.match(html, /Returned rows not fully reconciled/);
  assert.doesNotMatch(html, /Returned rows reconciled</);
});
