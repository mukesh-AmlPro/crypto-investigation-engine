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

const register = {items: [
  {id: 'x1', label: 'EX-001', kind: 'file', file_name: '<b>r.csv</b>', title: 'Receipt', integrity: 'intact', available: true},
  {id: 'x2', label: 'EX-002', kind: 'transaction', network: 'ethereum', reference: '0xab', title: 'Loss <tx>', integrity: 'not_applicable', available: true},
  {id: 'x3', label: 'EX-003', kind: 'wallet', network: 'tron', reference: 'Tz', title: 'Old', integrity: 'not_applicable', available: true, withdrawn_at: 't'},
  {id: 'x4', label: 'EX-004', kind: 'file', file_name: 'bad.pdf', title: 'Bad', integrity: 'hash_mismatch', available: true},
  {id: 'x5', label: 'EX-005', kind: 'wallet', network: 'tron', reference: 'Ty', title: 'Gone', integrity: 'not_applicable', available: false}]};
const opts = {note: 'Draft only', recipient_kinds: {exchange: 'Exchange', other: 'Other service'},
  record_options: {account_identity: 'Identity <KYC>', access_logs: 'Logins'}};

test('preservation panel lists drafts escaped and offers only citable exhibits', () => {
  const html = ui().preservationHtml({...opts, items: [{id: 'p"1', version: 2, recipient: '<img src=x>', recipient_kind: 'exchange',
    exhibit_ids: ['x2', 'x1'], created_at: '2026-12-23T10:00:00', created_by: 'a@example.test', sha256: 'f'.repeat(64),
    body_text: 'DRAFT <script>alert(1)</script>'}]}, register);
  assert.doesNotMatch(html, /<img src=x>/);
  assert.doesNotMatch(html, /<script>alert/);
  assert.match(html, /&lt;img src=x&gt;/);
  assert.match(html, /<td>v2<\/td>/);
  assert.match(html, /data-packet-download="p&quot;1"/);
  assert.match(html, /ffffffffffffffff…/);
  assert.match(html, /data-packet-exhibit="x1"/);
  assert.match(html, /data-packet-exhibit="x2" checked/);              // subjects pre-ticked, files not
  assert.doesNotMatch(html, /data-packet-exhibit="x1" checked/);
  for (const x of ['x3', 'x4', 'x5']) assert.doesNotMatch(html, new RegExp(`data-packet-exhibit="${x}"`));
  assert.match(html, /Loss &lt;tx&gt;/);
  assert.match(html, /&lt;b&gt;r\.csv&lt;\/b&gt;/);
  assert.match(html, /Identity &lt;KYC&gt;/);
  assert.match(html, /Draft preservation request/);
  assert.match(html, /Draft only/);
});

test('without a citable wallet or transaction there is no form', () => {
  const html = ui().preservationHtml({...opts, items: []}, {items: [register.items[0], register.items[2]]});
  assert.match(html, /No preservation requests drafted yet/);
  assert.doesNotMatch(html, /data-role="packet-form"/);
  assert.match(html, /Register the deposit wallets or transactions as exhibits first/);
});

test('form body collects ticked exhibits and records and omits an empty reference', () => {
  const field = v => ({value: v});
  const box = (attr, key, checked) => ({checked, dataset: {[attr]: key}});
  const form = {
    querySelector: sel => ({'[data-role="p-recipient"]': field(' Ex Ltd '), '[data-role="p-kind"]': field('exchange'), '[data-role="p-ref"]': field(' ')}[sel]),
    querySelectorAll: sel => sel === '[data-packet-exhibit]'
      ? [box('packetExhibit', 'x2', true), box('packetExhibit', 'x1', false)]
      : [box('packetRecord', 'access_logs', true), box('packetRecord', 'account_identity', false)]};
  const body = JSON.parse(JSON.stringify(ui().preservationBody(form)));
  assert.deepStrictEqual(body, {recipient: 'Ex Ltd', recipient_kind: 'exchange', exhibit_ids: ['x2'], records: ['access_logs']});
});

test('download file name is safe', () => {
  assert.strictEqual(ui().packetFileName({version: 3, recipient: '../Ex <Ltd>/ü'}), 'preservation-request-v3-ex-ltd.txt');
});
