const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function ui() {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  return ctx.caseMembersUi;
}

test('exhibit register lists numbers, escapes text, flags gaps and offers unregistered evidence', () => {
  const html = ui().exhibitHtml({note: 'n', next_label: 'EX-003', items: [
    {id: 'x1', label: 'EX-001', kind: 'file', title: '<b>Statement</b>', relevance: '<i>deposit</i>', file_name: 's.csv', file_sha256: 'abc',
      source: 'exchange', obtained_on: '2026-11-05', integrity: 'intact', available: true},
    {id: 'x2', label: 'EX-002', kind: 'transaction', title: 'Loss tx', network: 'tron', reference: 'ff', source: 'client',
      obtained_on: '2026-11-06', integrity: 'not_applicable', available: false, withdrawn_at: 't', withdraw_reason: 'dup'}],
    issues: [{exhibit: 'EX-001', detail: 'The vault reported a mismatch'}],
    unregistered: [{kind: 'file', target_id: 'f"9', name: '<script>x</script>'}]});
  assert.match(html, /<td>EX-001<\/td><td>&lt;b&gt;Statement&lt;\/b&gt;/);
  assert.match(html, /&lt;i&gt;deposit&lt;\/i&gt;/);
  assert.doesNotMatch(html, /<script>x<\/script>/);
  assert.match(html, /value="file\|f&quot;9"/);
  assert.match(html, /sha256 abc/);
  assert.match(html, /<td>Exchange<\/td>/);
  assert.match(html, /Intact at last check/);
  assert.match(html, /no longer available/);
  assert.match(html, /To resolve/);
  assert.match(html, /data-exhibit-withdraw="x1"/);
  assert.doesNotMatch(html, /data-exhibit-withdraw="x2"/);
  assert.match(html, /withdrawn: dup/);
  assert.match(html, /Register as EX-003/);
});

test('empty register without evidence explains how to add some and shows no form', () => {
  const html = ui().exhibitHtml({items: [], issues: [], unregistered: []});
  assert.match(html, /No exhibits registered yet/);
  assert.doesNotMatch(html, /data-role="exhibit-form"/);
  assert.match(html, /Upload evidence files or link wallets/);
});

test('exhibit form body splits the target and omits an empty relevance', () => {
  const vals = {'x-target': 'transaction|link-1', 'x-title': 'Loss tx', 'x-source': 'client', 'x-date': '2026-11-05', 'x-rel': ''};
  const body = ui().exhibitBody(r => vals[r] || '');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(body)), {kind: 'transaction', target_id: 'link-1', title: 'Loss tx', source: 'client', obtained_on: '2026-11-05'});
});
