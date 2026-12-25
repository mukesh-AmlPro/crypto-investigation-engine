'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const src = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const chunk = src.slice(src.indexOf('function landedHtml(d)'), src.indexOf('function renderTraceTables(t)'));
const ctx = {esc: s => String(s ?? '').replace(/</g, '&lt;'), G: {network: 'ethereum'}, addrLink: (n, a) => `[${a}]`,
  table: (h, rows) => JSON.stringify(rows)};
vm.runInNewContext(chunk + '\nthis.landedHtml = landedHtml;', ctx);

const deletionStart = src.indexOf('function pendingInvestigationDeletionHtml');
const deletionEnd = src.indexOf('async function loadInvestigations()', deletionStart);
const deletionContext = {
  esc: value => String(value ?? '').replace(/[&<>"']/g, char =>
    ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char])),
  fmtTime: value => value,
  badgeClass: () => 'b-warn',
};
vm.runInNewContext(src.slice(deletionStart, deletionEnd) +
  '\nthis.applySavedInvestigationDeletionResponse = applySavedInvestigationDeletionResponse;' +
  '\nthis.savedInvestigationDetailHtml = savedInvestigationDetailHtml;', deletionContext);

test('202 pending-deletion response keeps saved investigation detail accessible', () => {
  const classes = new Set(['hidden']);
  const detail = {
    classList: {remove: name => classes.delete(name), contains: name => classes.has(name)},
    innerHTML: '<p>old detail</p>',
  };
  const record = {
    id: 'test-saved-investigation', title: 'TEST FIXTURE <script>not real</script>',
    snapshot_integrity: 'intact', snapshot_sha256: 'a'.repeat(64), notes: 'fixture only',
    network: 'ethereum', address: '0xTEST', graph: {}, deletion_requested_at: '2026-12-12T00:00:00Z',
  };
  const button = {disabled: false, textContent: 'Delete'};
  const response = {status: 'deletion_requested', physical_deletion: false, investigation: record};
  assert.equal(deletionContext.applySavedInvestigationDeletionResponse(detail, response), true);
  assert.equal(classes.has('hidden'), false);
  assert.equal(detail.invData, record);
  assert.match(detail.innerHTML, /role="status"/);
  assert.match(detail.innerHTML, /Deletion request pending/);
  assert.match(detail.innerHTML, /remains available/);
  assert.match(detail.innerHTML, /no records or files have been physically deleted/);
  assert.match(detail.innerHTML, /disabled aria-disabled="true">Deletion request pending/);
  assert.doesNotMatch(detail.innerHTML, /data-invact="delete"/);
  assert.match(detail.innerHTML, /&lt;script&gt;not real/);
  const reopened = deletionContext.savedInvestigationDetailHtml(record);
  assert.match(reopened, /role="status"/);
  assert.match(reopened, /disabled aria-disabled="true">Deletion request pending/);
});

test('destinations table shows entity, share and deposit addresses', () => {
  const html = ctx.landedHtml({available: true, seed_sent: [{asset: 'ETH', amount: '12'}], unlabelled_endpoints: 2, note: 'Not taint-adjusted.',
    categories: [{category: 'exchange', received: [{asset: 'ETH', amount: '8.5', share_of_sent: 70.8}],
      entities: [{entity: '<Binance>', source: 'pack', received: [{asset: 'ETH', amount: '7.5', share_of_sent: 62.5}],
        addresses: [{address: '0xdep', hop: 2, deposits: [{}, {}]}]}]}]});
  assert.match(html, /Seed sent in the first hop: <b>12 ETH/);
  assert.match(html, /&lt;Binance>/);
  assert.match(html, /62.5% of sent/);
  const mixed = ctx.landedHtml({available: true, seed_sent: [{asset: 'BTC', amount: '0.07'}], unlabelled_endpoints: 0, note: '', categories: [{category: 'exchange', received: [],
    entities: [{entity: 'x', source: 'y', addresses: [], received: [{asset: 'BTC', amount: '44', share_of_sent: 60320.7}]}]}]});
  assert.match(mixed, /more than the start wallet sent, so other money is in it/);
  assert.doesNotMatch(mixed, /60320/);
  assert.match(html, /\[0xdep\]/);
  assert.match(html, /2 unlabelled end address/);
  assert.match(html, /Not taint-adjusted/);
});

test('backward or empty traces explain themselves', () => {
  assert.match(ctx.landedHtml({available: false, reason: 'forward only'}), /forward only/);
  assert.match(ctx.landedHtml(undefined), /Run a forward trace/);
  assert.match(ctx.landedHtml({available: true, seed_sent: [], categories: [], unlabelled_endpoints: 0, note: 'n'}), /No labelled destination/);
});
