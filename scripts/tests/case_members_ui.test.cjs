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
