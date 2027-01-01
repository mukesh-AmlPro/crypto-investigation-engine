'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/app.js'), 'utf8');
const code = source.slice(source.indexOf('async function readSession'), source.indexOf("$('loginForm').addEventListener"));

function setup({me, panel = async () => {}}) {
  const nodes = {}, log = [];
  const $ = id => nodes[id] ||= {id, style: {}, classList: {add: c => log.push(`${id}+${c}`), remove: c => log.push(`${id}-${c}`)}};
  const doc = new EventTarget();
  doc.readyState = 'complete';
  doc.addEventListener('amlpro:workspace-ready', () => log.push('ready'));
  const ctx = {$, Event, document: doc, api: me, showAuth: m => log.push('auth:' + m), msg: (n, t) => log.push(`${n.id}:${t}`), setTimeout: fn => fn(), signedInUser: null, enrollReturnsToApp: false,
    initIntel: panel, refreshCases: async () => {}, refreshMfaStatus: async () => {}, refreshSessions: async () => {}, refreshEntitlements: async () => {}, refreshUsers: async () => {}, refreshAudit: async () => {}};
  vm.runInNewContext(code, ctx);
  return {boot: ctx.bootAuthenticatedWorkspace, log, ctx};
}
const user = {user: {email: 'a@b.test', role: 'super_admin', display_name: 'A'}};
const fail = status => Object.assign(new Error('failed ' + status), {status});

test('a panel that fails to load does not look like a sign-out', async () => {
  const {boot, log} = setup({me: async () => user, panel: async () => { throw fail(503); }});
  await boot();
  assert.ok(!log.includes('auth:login'));
  assert.ok(log.some(x => /^toast:.*still signed in/.test(x)));
});

test('a panel that throws at once is handled the same way', async () => {
  const {boot, log} = setup({me: async () => user, panel: () => { throw new Error('x'); }});
  await boot();
  assert.ok(!log.includes('auth:login'));
});

test('one connection failure is retried before the sign-in page appears', async () => {
  let calls = 0;
  const {boot, log} = setup({me: async () => { if (++calls === 1) throw fail(0); return user; }});
  await boot();
  assert.equal(calls, 2);
  assert.ok(!log.includes('auth:login') && log.includes('appShell-hidden'));
});

test('an ended session goes to sign-in at once, an outage says why', async () => {
  let calls = 0;
  const ended = setup({me: async () => { calls++; throw fail(401); }});
  await ended.boot();
  assert.equal(calls, 1);
  assert.deepEqual(ended.log, ['auth:login']);
  const down = setup({me: async () => { throw fail(503); }});
  await down.boot();
  assert.deepEqual(down.log, ['auth:login', 'loginMessage:failed 503']);
});

test('an enrollment-only session starts no panels until MFA finishes', async () => {
  let pending = true;
  const {boot, log, ctx} = setup({
    me: async () => ({...user, mfa_enrollment_required: pending}),
    panel: async () => log.push('panel')
  });
  await boot();
  assert.equal(ctx.signedInUser, null);
  assert.deepEqual(log, ['auth:enroll']);
  pending = false;
  await boot();
  assert.equal(ctx.signedInUser, user.user);
  assert.deepEqual(log, ['auth:enroll', 'authScreen+hidden', 'appShell-hidden', 'ready', 'panel']);
});

test('a slow session check leaves protected panels idle', async () => {
  let answer;
  const {boot, ctx, log} = setup({me: () => new Promise(resolve => { answer = resolve; })});
  const task = boot();
  assert.deepEqual(log, []);
  assert.equal(ctx.signedInUser, null);
  answer(user);
  await task;
  assert.deepEqual(log, ['authScreen+hidden', 'appShell-hidden', 'ready']);
});


test('sign-out clears only workspace data and carries a fixed notice into a fresh document', () => {
  const reset = source.slice(source.indexOf('function hideWorkspace'), source.indexOf('function showAuth'));
  for (const reason of ['confirmed', 'expired', 'unconfirmed', 'password']) {
    const keys = ['amlpro_tabs', 'amlpro_pending_search', 'amlpro_work_case'];
    const store = new Map(keys.map(key => [key, 'previous-account']));
    store.set('other-application', 'keep');
    const log = [], doc = new EventTarget();
    doc.addEventListener('amlpro:workspace-hidden', () => log.push('hide'));
    const ctx = {
      Event, document: doc, signedInUser: {id: 'before'}, pendingMfaToken: 'old',
      cancelWorkspaceReads: () => log.push('abort'), closeStepUp: value => log.push(value),
      $: id => ({classList: {add: c => log.push(id + c)}}), msg: (node, message, kind) => log.push(kind),
      showAuth: mode => log.push(mode),
      history: {replaceState: (a, b, href) => log.push(href)},
      location: {pathname: '/dashboard/', search: '?case=old', hash: '#cases', replace: href => log.push(href)},
      sessionStorage: {getItem: key => store.get(key), setItem: (key, val) => store.set(key, val),
        removeItem: key => store.delete(key)}
    };
    vm.runInNewContext(reset, ctx);
    ctx.leaveWorkspace(reason);
    assert.equal(ctx.signedInUser, null);
    assert.equal(ctx.pendingMfaToken, null);
    assert.deepEqual(log, ['abort', false, 'appShellhidden', 'hide', '/dashboard/?signed-out=1']);
    assert.ok(keys.every(key => !store.has(key)));
    ctx.signedOutScreen();
    assert.deepEqual([...store], [['other-application', 'keep']]);
    const expected = reason === 'confirmed' ? [] : [reason === 'password' ? 'success' : 'error'];
    assert.deepEqual(log.slice(5), ['/dashboard/', 'login', ...expected]);
  }
});

test('recent tabs survive a refresh only for the same user and tenant', () => {
  const shell = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/shell.js'), 'utf8');
  const code = shell.slice(shell.indexOf('function saveTabs()'), shell.indexOf('function renderTabs()'));
  const owner = {id: 'account', tenant_id: 'tenant'};
  let saved = null;
  const ctx = {signedInUser: owner, tabs: [], renderTabs: () => {},
    sessionStorage: {getItem: () => saved, setItem: (_, value) => { saved = value; }, removeItem: () => { saved = null; }}};
  vm.runInNewContext(code, ctx);
  ctx.addTab('wallet', 'bitcoin', 'sample');
  const original = saved;
  ctx.tabs = [];
  ctx.restoreTabs();
  assert.equal(ctx.tabs[0].ref, 'sample');
  for (const user of [{...owner, id: 'other'}, {...owner, tenant_id: 'other'}, null]) {
    ctx.signedInUser = user;
    saved = original;
    ctx.restoreTabs();
    assert.equal(ctx.tabs.length, 0);
    assert.equal(saved, null);
  }
  ctx.addTab('wallet', 'bitcoin', 'late');
  assert.equal(saved, null);
  ctx.signedInUser = owner;
  saved = JSON.stringify(JSON.parse(original).tabs);
  ctx.restoreTabs();
  assert.equal(ctx.tabs.length, 0, 'legacy tabs have no verified owner');
});

// The wallet and its keyboard path must be usable before an unrelated catalogue answers.
function intelBoot() {
  const js = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/intel.js'), 'utf8');
  const nodes = {}, log = [];
  const $ = id => nodes[id] ||= {id, innerHTML: '', requestSubmit: () => log.push('search')};
  let labels, chains;
  const catalogue = new Promise(resolve => { labels = resolve; });
  const networks = new Promise(resolve => { chains = resolve; });
  const ctx = {
    $, signedInUser: {role: 'analyst'}, esc: String, Event, window: new EventTarget(),
    document: {querySelectorAll: () => [{classList: {toggle: (_, hidden) => log.push('hidden=' + hidden)}}]},
    location: {}, sessionStorage: {getItem: () => 'sample', removeItem: () => log.push('consumed')},
    api: path => path === '/api/v1/chains' ? networks : catalogue,
    fillNetworkSelect: id => log.push(id), showPage: () => log.push('route'), notify: () => log.push('error')
  };
  vm.runInNewContext(js.slice(js.indexOf('async function initIntel()'), js.indexOf('async function loadOverview()')), ctx);
  return {ctx, $, log, boot: ctx.initIntel(), chains: () => chains({networks: [{id: 'bitcoin'}]}),
    labels: () => labels({classifications: ['Community'], categories: ['Sample']})};
}

test('network ready routes once, hides admin controls and runs the pending search while labels wait', async () => {
  const {log, $, boot, chains, labels} = intelBoot();
  chains();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(log.slice(-5), ['walletNetwork', 'hidden=true', 'route', 'consumed', 'search']);
  assert.equal($('lbClass').innerHTML, '');
  labels();
  await boot;
  assert.match($('lbClass').innerHTML, /Community/);
  assert.equal(log.filter(entry => entry === 'route').length, 1);
});

test('a prior account cannot populate label selectors or consume the next search', async () => {
  for (const beforeChains of [true, false]) {
    const {ctx, $, log, boot, chains, labels} = intelBoot();
    if (!beforeChains) {
      chains();
      await new Promise(resolve => setImmediate(resolve));
    }
    ctx.signedInUser = {role: 'super_admin'};
    const previous = log.slice();
    if (beforeChains) chains();
    labels();
    await boot;
    assert.deepEqual(log, previous);
    assert.equal($('lbCategory').innerHTML, '');
    if (beforeChains) assert.deepEqual(log, []);
  }
});
