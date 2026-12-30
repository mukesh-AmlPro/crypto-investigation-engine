const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function loadUi(context = {}) {
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/workspace-search.js'), 'utf8'), context);
  return context.workspaceSearchUi;
}

test('home displays actual consumed, reserved and remaining monthly allowance', () => {
  const {homeHtml} = loadUi();
  const html = homeHtml({plan_usage: {plan: 'pro', period: '2026-12', usage: {
    wallet_searches: {used: 3, reserved: 1, remaining: 0, limit: 4},
    transaction_searches: {used: 0, reserved: 0, remaining: 20, limit: 20}
  }}});
  assert.match(html, /Membership: pro · UTC month 2026-12/);
  assert.match(html, /Wallet searches: 3 used, 1 in progress, 0 remaining \/ 4/);
  assert.match(html, /Transaction searches: 0 used, 0 in progress, 20 remaining \/ 20/);
});

test('unlimited and unavailable usage are represented accurately', () => {
  const {homeHtml} = loadUi();
  const metric = {used: 12, reserved: 0, remaining: null, limit: 10, unlimited: true};
  const html = homeHtml({plan_usage: {plan: '<free>', period: '2026-12', usage: {
    wallet_searches: metric, transaction_searches: metric
  }}});
  assert.match(html, /&lt;free&gt;/);
  assert.match(html, /12 used, 0 in progress, no limit/);
  assert.doesNotMatch(html, /remaining \/ 10/);
  assert.match(homeHtml({plan_usage: null}), /usage unavailable/);
  assert.match(homeHtml({}), /usage unavailable/);
});

test('refresh replaces the prior summary and ignores a late response from another session', async () => {
  let current;
  const pending = [];
  const card = {
    children: [],
    querySelector: () => current,
    insertBefore: box => { current = box; }
  };
  const context = {
    signedInUser: {id: 'first'},
    document: {
      addEventListener() {},
      readyState: 'complete',
      getElementById: () => card,
      createElement() {
        const box = {dataset: {}, remove() { if (current === box) current = undefined; }};
        return box;
      }
    },
    api: url => {
      assert.equal(url, '/api/v1/home');
      return new Promise(resolve => pending.push(resolve));
    }
  };
  const {refreshHome} = loadUi(context);
  const first = refreshHome();
  const oldBox = current;
  context.signedInUser = {id: 'second'};
  const second = refreshHome();
  pending[1]({cases_by_status: {open: 2}});
  await second;
  pending[0]({cases_by_status: {open: 99}});
  await first;
  assert.match(current.innerHTML, /2 open/);
  assert.equal(oldBox.innerHTML, undefined);
  context.signedInUser = null;
  await refreshHome();
  assert.equal(current, undefined);
});
