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
  {id: 'x1', label: 'EX-001', kind: 'file', file_name: '<b>chat.txt</b>', title: 'Chat', integrity: 'intact', available: true},
  {id: 'x2', label: 'EX-002', kind: 'transaction', network: 'ethereum', reference: '0xab', title: 'Loss <tx>', integrity: 'not_applicable', available: true},
  {id: 'x3', label: 'EX-003', kind: 'wallet', network: 'tron', reference: 'Tz', title: 'Old', integrity: 'not_applicable', available: true, withdrawn_at: 't'},
  {id: 'x4', label: 'EX-004', kind: 'file', file_name: 'bad.pdf', title: 'Bad', integrity: 'hash_mismatch', available: true}]};
const opts = {note: 'Draft only; AMLPro does not file', authority_kinds: {police: 'Police', court: 'Court'},
  statement_by: {victim: 'the victim', investigator: 'the case <investigator>'}};
const authority = {items: [
  {id: 'r"1', authority: '<i>Cyber cell</i>', submitted_on: '2026-11-10', state: {status: 'submitted'}},
  {id: 'r2', authority: 'Gone', submitted_on: '2026-11-11', withdrawn_at: 't', state: {status: 'withdrawn'}}]};

test('referral documents panel lists drafts escaped and offers citable exhibits and live referrals', () => {
  const html = ui().referralDocHtml({...opts, items: [{id: 'd"1', version: 2, authority: '<img src=x>', authority_kind: 'police', jurisdiction: 'IN',
    exhibit_ids: ['x2'], created_at: '2026-12-23T10:00:00', created_by: 'a@example.test', sha256: 'e'.repeat(64),
    body_text: 'DRAFT <script>alert(1)</script>'}]}, register, authority);
  assert.doesNotMatch(html, /<img src=x>/);
  assert.doesNotMatch(html, /<script>alert/);
  assert.match(html, /&lt;img src=x&gt;/);
  assert.match(html, /Police, IN/);
  assert.match(html, /<td>v2<\/td>/);
  assert.match(html, /data-refdoc-download="d&quot;1"/);
  assert.match(html, /eeeeeeeeeeeeeeee…/);
  assert.match(html, /data-refdoc-exhibit="x1" checked/);
  assert.match(html, /data-refdoc-exhibit="x2" checked/);
  for (const x of ['x3', 'x4']) assert.doesNotMatch(html, new RegExp(`data-refdoc-exhibit="${x}"`));
  assert.match(html, /value="r&quot;1">Supplements &lt;i&gt;Cyber cell&lt;\/i&gt; \(2026-11-10\)/);
  assert.doesNotMatch(html, /value="r2"/);                              // withdrawn referral is not offered
  assert.match(html, /Statement by the case &lt;investigator&gt;/);
  assert.match(html, /&lt;b&gt;chat\.txt&lt;\/b&gt;/);
  assert.match(html, /Draft referral document/);
  assert.match(html, /AMLPro does not file/);
});

test('without a citable wallet or transaction there is no form; without referrals no supplement choice', () => {
  const none = ui().referralDocHtml({...opts, items: []}, {items: [register.items[0], register.items[2]]}, authority);
  assert.match(none, /No referral documents drafted yet/);
  assert.doesNotMatch(none, /data-role="refdoc-form"/);
  assert.match(none, /Register the loss transactions or receiving wallets as exhibits first/);
  const noRefs = ui().referralDocHtml({...opts, items: []}, register, {items: []});
  assert.match(noRefs, /data-role="refdoc-form"/);
  assert.doesNotMatch(noRefs, /data-role="r-referral"/);
});

test('form body keeps the statement text, ticked exhibits and optional fields', () => {
  const field = v => ({value: v});
  const fields = {'r-authority': field(' Cyber cell '), 'r-kind': field('police'), 'r-jur': field('in'), 'r-by': field('victim'),
    'r-referral': field('r1'), 'r-statement': field('Line one\n\nLine two'), 'r-preservation': {checked: false}};
  const form = {
    querySelector: sel => fields[sel.match(/data-role="([^"]+)"/)[1]],
    querySelectorAll: () => [{checked: true, dataset: {refdocExhibit: 'x2'}}, {checked: false, dataset: {refdocExhibit: 'x1'}}]};
  const body = JSON.parse(JSON.stringify(ui().referralDocBody(form)));
  assert.deepStrictEqual(body, {authority: 'Cyber cell', authority_kind: 'police', statement: 'Line one\n\nLine two', statement_by: 'victim',
    exhibit_ids: ['x2'], include_preservation: false, jurisdiction: 'IN', referral_id: 'r1'});
  delete fields['r-referral'];
  fields['r-jur'] = field('');
  const plain = JSON.parse(JSON.stringify(ui().referralDocBody(form)));
  assert.ok(!('referral_id' in plain) && !('jurisdiction' in plain));
});

test('download file name is safe', () => {
  assert.strictEqual(ui().referralDocFileName({version: 4, authority: '../Cyber <Cell>/ü'}), 'referral-document-v4-cyber-cell.txt');
});
