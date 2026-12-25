'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/app.js'), 'utf8');
const code = source.slice(source.indexOf('async function readSession'), source.indexOf("$('loginForm').addEventListener"));

function setup({me, panel = async () => {}}) {
  const nodes = {}, log = [];
  const $ = id => nodes[id] ||= {id, style: {}, classList: {add: c => log.push(`${id}+${c}`), remove: c => log.push(`${id}-${c}`)}};
  const ctx = {$, document: {readyState: 'complete'}, api: me, showAuth: m => log.push('auth:' + m), msg: (n, t) => log.push(`${n.id}:${t}`), setTimeout: fn => fn(), signedInUser: null, enrollReturnsToApp: false,
    initIntel: panel, refreshCases: async () => {}, refreshMfaStatus: async () => {}, refreshSessions: async () => {}, refreshEntitlements: async () => {}, refreshUsers: async () => {}, refreshAudit: async () => {}};
  vm.runInNewContext(code, ctx);
  return {boot: ctx.bootAuthenticatedWorkspace, log};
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
