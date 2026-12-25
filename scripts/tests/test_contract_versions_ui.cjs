'use strict';
// S4.9: contract versions at a transaction's block. Synthetic responses only; no chain data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const fn = source.match(/function contractVersionsMarkup\(d, network\) \{[\s\S]*?\n\}/);
const tableFn = source.match(/function table\(headers, rows\) \{[\s\S]*?\n\}/);
assert.ok(fn && tableFn, 'formatter and table helper exist');
const esc = value => String(value).replace(/[&<>"']/g, ch => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch]));
const render = d => runInNewContext(tableFn[0] + fn[0] + '; contractVersionsMarkup', {esc, addrLink: (_n, a) => '<a>' + esc(a) + '</a>'})(d, 'ethereum');
const A = '0x' + 'b2'.repeat(20), OLD = '0x' + 'c3'.repeat(20), NEW = '0x' + 'c4'.repeat(20);
const read = (impl, hash) => ({state: 'read', kind: 'EIP-1967 proxy', code_hash: '0x' + '1'.repeat(64), implementation: impl, implementation_code_hash: hash, notes: []});

test('an upgrade after the transaction shows both implementations and the change', () => {
  const html = render({block: 1000, read_at_block: 999, summary: {same: 0, changed: 1, unknown: 0, changed_in_transaction: []}, not_checked: [], limitations: ['TEST limit'], source: 'TEST FIXTURE',
    contracts: [{address: A, roles: ['called'], before_block: read(OLD, '0x' + '2'.repeat(64)), latest: read(NEW, '0x' + '3'.repeat(64)), same_now: false, changes: [`It forwarded calls to ${OLD} then and to ${NEW} now.`]}]});
  assert.match(html, /changed since/);
  assert.ok(html.includes(OLD) && html.includes(NEW));
  assert.match(html, /Before block 1000/);
  assert.match(html, /read at block 999, the block before the transaction/);
  assert.match(html, /TEST limit/);
  assert.doesNotMatch(html, /changed during this transaction/);
});

test('not read is never shown as the same, and hostile text is escaped', () => {
  const html = render({block: 5, read_at_block: 4, summary: {same: 0, changed: 0, unknown: 1, changed_in_transaction: [A]}, not_checked: ['x', 'y'], limitations: [], source: 's',
    contracts: [{address: A, roles: ['emitted events'], before_block: {state: 'not read', reason: '<img src=x onerror=alert(1)>'}, latest: read(null, null), same_now: null, changes: ['Not compared']}]});
  assert.match(html, /not read/);
  assert.match(html, /badge warn">unknown/);
  assert.doesNotMatch(html, /badge">same now/);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /changed during this transaction/);
  assert.match(html, /2 more contract\(s\)/);
});
