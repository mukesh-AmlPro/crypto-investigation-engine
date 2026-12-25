const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('case members UI renders shares and escapes emails', () => {
  const ctx = {globalThis: {}};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const ui = ctx.caseMembersUi;
  assert.match(ui.url('AML 1'), /\/api\/v1\/cases\/AML%201\/members$/);
  assert.match(ui.rows([], false), /Not shared/);
  const html = ui.rows([{user_id: 'u1', email: '<b>x@y</b>', access: 'editor'}], true);
  assert.match(html, /&lt;b&gt;x@y&lt;\/b&gt; · can edit/);
  assert.match(html, /data-remove-member="u1"/);
  assert.doesNotMatch(ui.rows([{user_id: 'u1', email: 'a@b', access: 'viewer'}], false), /Remove/);
});

test('submission links list shows usage and a revoke button only while active', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const ui = ctx.caseMembersUi;
  assert.match(ui.linksUrl('C1'), /\/api\/v1\/cases\/C1\/submission-links$/);
  assert.match(ui.linkRows([]), /No submission links yet/);
  const html = ui.linkRows([{id: 'l1', used_files: 1, max_files: 5, expires_at: '2026-12-20T10:00:00', active: true},
                            {id: 'l2', used_files: 0, max_files: 1, expires_at: '2026-12-19T10:00:00', active: false, revoked_at: 't'}]);
  assert.match(html, /1 of 5 files · expires 2026-12-20 10:00 UTC · active <button[^>]*data-revoke-link="l1"/);
  assert.match(html, /revoked<\/li>/);
});

test('client access panel escapes text and hides management for non-owners', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const ui = ctx.caseMembersUi;
  const owner = ui.clientHtml({can_manage: true, items: [{user_id: 'c1', email: 'c@x'}], updates: [{body: '<i>hi</i>', created_by: 'a', created_at: '2026-12-18T10:00'}]});
  assert.match(owner, /data-remove-client="c1"/);
  assert.match(owner, /&lt;i&gt;hi&lt;\/i&gt;/);
  assert.match(owner, /Give client access/);
  const other = ui.clientHtml({can_manage: false, items: [], updates: []});
  assert.doesNotMatch(other, /Give client access/);
  assert.match(other, /No client has access/);
});

test('hypothesis board keeps facts, alternatives and questions apart and escapes text', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const html = ctx.caseMembersUi.hypHtml([{statement: '<b>X</b>', status: 'supported', version: 2, status_reason: 'r',
    supporting: [{kind: 'note', id: 'n1'}], contradicting: [], alternatives: ['alt'], open_questions: ['q?']}]);
  assert.match(html, /&lt;b&gt;X&lt;\/b&gt;/);
  assert.match(html, /Supporting facts<\/div><ul[^>]*><li>note n1<\/li>/);
  assert.doesNotMatch(html, /Contradicting facts/);
  assert.match(html, /Plausible alternatives<\/div><ul[^>]*><li>alt<\/li>/);
  assert.match(html, /Open questions<\/div><ul[^>]*><li>q\?<\/li>/);
});

test('tasks panel marks overdue legal deadlines and offers done only for open tasks', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const html = ctx.caseMembersUi.taskHtml([{id: 't1', title: '<b>Court</b>', kind: 'legal_deadline', status: 'open', due_date: '2020-01-01', overdue: true},
                                          {id: 't2', title: 'Done one', kind: 'task', status: 'done', overdue: false}]);
  assert.match(html, /<b>Legal deadline:<\/b> &lt;b&gt;Court&lt;\/b&gt;/);
  assert.match(html, /overdue<\/b> <button[^>]*data-task-done="t1"/);
  assert.doesNotMatch(html, /data-task-done="t2"/);
});

test('quality review lists checks with plain labels and next actions', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const html = ctx.caseMembersUi.qualityHtml({overall: 'fail', note: 'n', checks: [{status: 'fail', finding: '<x>', next_action: 'Add evidence'}]});
  assert.match(html, /Report quality review · Fix/);
  assert.match(html, /<b>Fix<\/b> &lt;x&gt; <span class="hint">→ Add evidence/);
});

test('case export history lists who exported what and escapes values', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const ui = ctx.caseMembersUi;
  assert.match(ui.exportsHtml({items: []}), /No exports recorded/);
  const html = ui.exportsHtml({items: [{what: 'Case report', format: 'pdf', reference: 'RPT-1', actor: '<i>a@b</i>',
    at: '2026-12-18T10:00:00Z', content_sha256: 'a'.repeat(64)}], truncated: true, limit: 500, note: 'Recorded only'});
  assert.match(html, /Case report \(pdf\) · RPT-1 · &lt;i&gt;a@b&lt;\/i&gt;/);
  assert.match(html, /SHA-256 aaaaaaaaaaaaaaaa…/);
  assert.match(html, /latest 500 exports only/);
  assert.doesNotMatch(html, /<i>/);
});

test('redaction preview leads with sharing restrictions and keeps review guidance', () => {
  const ctx = {};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const render = ctx.caseMembersUi.redactionText;
  const preview = {note: 'Review before sharing.', redactions: [{count: 2, kind: 'emails'}], redacted_text: '[masked]'};
  assert.match(render({...preview, truncated: true}), /^Incomplete preview\. Do not share/);
  assert.match(render({...preview, shareable: false}), /^Do not share this preview/);
  assert.equal(render({...preview, shareable: true}), 'Review before sharing.\nRedacted: 2 emails\n\n[masked]');
});

test('redacted copy result names both hashes, keeps the original unchanged and asks for a read before sharing', () => {
  const ctx = {};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  const text = ctx.caseMembersUi.redactedCopyText({original_filename: 'chat.redacted.txt', sha256: 'b'.repeat(64),
    source_file_id: 'f-1', source_sha256: 'a'.repeat(64), redactions: [{count: 1, kind: 'e-mail'}], note: 'Read the copy before sharing it.'});
  assert.match(text, /^Saved chat\.redacted\.txt \(SHA-256 b{64}\)/);
  assert.match(text, /Source file f-1, SHA-256 a{64}, unchanged/);
  assert.match(text, /Redacted: 1 e-mail\nRead the copy before sharing it\.$/);
  const src = fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8');
  assert.match(src, /\/redacted-copy', \{method: 'POST'\}/);
  assert.match(src, /data-role="redact-copy" hidden/);
});
