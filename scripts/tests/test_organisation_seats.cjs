const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('Plans refresh counts active investigators and keeps inactive assignments visible', async () => {
  const items = [];
  const plans = ['free', 'pro'].map(plan => ({plan, wallet_searches: 10, transaction_searches: 5}));
  const assignments = ['paid', 'paused', 'absent'].map(user_id => ({user_id, plan: 'pro'}));
  const panel = {addEventListener() {}};
  let refresh;
  vm.runInNewContext(fs.readFileSync(require.resolve('../../frontend/controlcentre.js'), 'utf8'), {
    document: {addEventListener: (_, ready) => ready()},
    window: {addEventListener() {}}, setInterval() {},
    $: id => id === 'ccPlansRefresh' ? {addEventListener: (_, fn) => { refresh = fn; }} : panel,
    escapeHtml: String,
    table: (_, rows) => rows.map(row => row.join('|')).join('\n'),
    api: path => path === '/api/v1/auth/users' ? {items} : {plans, assignments}
  });
  await refresh();
  assert.match(panel.innerHTML, /Active investigator seats: 0/);
  for (const id of ['default', 'paid', 'paused', 'admin']) {
    items.push({id, email: id + '@example.test', is_active: id !== 'paused',
      role: id === 'admin' ? 'super_admin' : 'investigator'});
  }
  await refresh();
  assert.match(panel.innerHTML, /Active investigator seats: 2/);
  assert.match(panel.innerHTML, /FREE\|1\|/);
  assert.match(panel.innerHTML, /PRO\|1\|/);
  assert.match(panel.innerHTML, /paused@example\.test\|Inactive\|.*value="pro" selected/);
  assert.doesNotMatch(panel.innerHTML, /admin@example/);
  items[2].is_active = true;
  await refresh();
  assert.match(panel.innerHTML, /PRO\|2\|/);
});
