'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/dbintel.js'), 'utf8'), ctx);

test('renders live figures and escapes dataset names', () => {
  const html = ctx.dbIntelUx.render({computed_at: 't', compute_seconds: 1, cached: false, note: 'n',
    storage: {database_bytes: 1048576, volume_used_bytes: 2097152, volume_total_bytes: 4194304, volume_used_pct: 50, volume_free_bytes: 1, backups_bytes: 0, backup_limit_bytes: 1, staged_import_bytes: 0, free_pages: 0, bytes_by_table: null},
    address_labels_total: {labels: 3, unique_addresses: 1},
    label_datasets: [{dataset: '<D>', origin: 'import', labels: 3, unique_addresses: 1, duplicate_labels: 2, by_network: {ethereum: 3}, by_category: {scam: 3}, licence: 'L'}],
    sanctions: [], research_observations: {}, mbal: {import: {status: 'imported', rows_done: 5, expected_rows: 10, progress_pct: 50},
      stored_records: 4, unique_addresses: 3, duplicate_records_skipped: 1, quarantined_records: 1, quarantine_reasons: {x: 1},
      by_network: {ethereum: {records: 4, unique_addresses: 3}}, by_category: {scam: 4}, licence: 'none'}});
  assert.match(html, /&lt;D>/);
  assert.match(html, /50%/);
  assert.match(html, /Quarantined records/);
});

test('the page says when the first count or a new count is running', () => {
  const vm2 = require('node:vm'), c = {document: {addEventListener() {}}, window: {}};
  vm2.runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/dbintel.js'), 'utf8'), c);
  assert.match(c.dbIntelUx.render({counting: true, note: 'The first count is running.'}), /first count is running/);
});
