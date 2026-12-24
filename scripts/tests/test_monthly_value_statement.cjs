const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require.resolve('../../frontend/app.js'), 'utf8');

function fixture() {
  const panel = {};
  const snapshot = {
    period: '2026-12', plan: 'free', message: 'Free access',
    usage: {
      wallet_searches: {used: 3, reserved: 2, limit: 5, remaining: 0},
      transaction_searches: {used: 4, reserved: 0, limit: 5, remaining: 1}
    }
  };
  const context = {
    signedInUser: {id: 1}, $: () => panel, escapeHtml: String,
    markDownloadButtons() {},
    async api(path) {
      assert.equal(path, '/api/v1/entitlements/me');
      return snapshot;
    }
  };
  vm.runInNewContext(source.slice(source.indexOf('function monthlyValueStatement('),
    source.indexOf('async function refreshMfaStatus(')), context);
  return {context, panel, snapshot};
}

test('statement uses consumed searches and preserves quota information', async () => {
  const {context, panel} = fixture();
  await context.refreshEntitlements();
  assert.match(panel.innerHTML, /Monthly customer value statement/);
  assert.match(panel.innerHTML, /2026-12 UTC, month to date.*<strong>7<\/strong> \(3 wallet, 4 transaction\)/);
  assert.match(panel.innerHTML, /2 in progress/);
  assert.match(panel.innerHTML, /0 remaining \/ 5/);
});

test('UTC rollover replaces prior totals and distinguishes zero from missing data', async () => {
  const {context, panel, snapshot} = fixture();
  await context.refreshEntitlements();
  snapshot.period = '2027-01';
  for (const metric of Object.values(snapshot.usage)) Object.assign(metric, {used: 0, unlimited: true});
  await context.refreshEntitlements();
  assert.match(panel.innerHTML, /2027-01 UTC.*<strong>0<\/strong>/);
  assert.doesNotMatch(panel.innerHTML, /2026-12/);
  snapshot.usage.wallet_searches.used = null;
  await context.refreshEntitlements();
  assert.match(panel.innerHTML, /statement unavailable/);
  context.api = async () => { throw Error('Offline'); };
  await context.refreshEntitlements();
  assert.match(panel.innerHTML, /Retry usage/);
  assert.doesNotMatch(panel.innerHTML, /statement/);
});

test('late response cannot replace another account’s panel', async () => {
  const {context, panel} = fixture();
  const pending = context.refreshEntitlements();
  context.signedInUser = {id: 2};
  panel.innerHTML = 'New account';
  await pending;
  assert.equal(panel.innerHTML, 'New account');
});
