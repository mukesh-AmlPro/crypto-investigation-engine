'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/state-diff.js'), 'utf8');
const esc = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
const table = (headers, rows) => rows.length
  ? '<table><thead>' + headers.map(esc).join('|') + '</thead><tbody>' +
    rows.map(row => '<tr>' + row.map(cell => '<td>' + cell + '</td>').join('') + '</tr>').join('') + '</tbody></table>'
  : '<div class="empty">No records</div>';

function render(data) {
  const context = {};
  vm.runInNewContext(source, context);
  return context.renderEvmStateDiff(data, 'ethereum', esc, (_network, address) => '<a>' + esc(address) + '</a>',
    table, value => value || '—');
}

test('EVM state diff renders raw slot before/after evidence and provenance', () => {
  const html = render({
    state: 'canonical executed transaction', account_count: 1, storage_changes_count: 1,
    source: 'Public RPC', retrieved_at: '2026-12-11T00:00:00Z',
    accounts: [{address: '0x' + '11'.repeat(20), balance_before: '1', balance_after: '2',
      native_delta: '1', storage_slots_changed: 1, storage_changes: [{slot: '0x' + 'aa'.repeat(32),
        before: '0x' + '00'.repeat(32), after: '0x' + '01'.repeat(32), change: 'updated'}]}],
    limitations: ['Raw storage; no ABI interpretation.']
  });
  assert.match(html, /Changed storage slots/);
  assert.match(html, /Before \(hex\)/);
  assert.match(html, /0x[0]{64}/);
  assert.match(html, /0x[0]{63}1/);
  assert.match(html, /canonical executed transaction/);
  assert.match(html, /Public RPC/);
  assert.match(html, /no ABI interpretation/);
});

test('EVM state diff escapes provider text and reports bounded or empty output', () => {
  const html = render({state: '<script>alert(1)</script>', account_count: 0, truncated: true,
    storage_changes_count: 0, storage_changes_truncated: true, source: '<img src=x>',
    accounts: [], limitations: []});
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.match(html, /&lt;img src=x&gt;/);
  assert.match(html, /truncated by safety limits/);
  assert.match(html, /No records/);
});
