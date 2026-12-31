const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const src = fs.readFileSync(path.join(__dirname, '../../frontend/app.js'), 'utf8');
const code = src.slice(src.indexOf('const API_LIMIT_MS'), src.indexOf('let stepUpResolver'));
const make = apiRaw => { const c = vm.createContext({apiRaw, AbortController, setTimeout: (f, ms) => setTimeout(f, ms / 4000), clearTimeout, navigator: {onLine: true}, signedInUser: null, errorText: d => d.detail});
  vm.runInContext(code, c); return c.api; };
const hangs = (p, o) => new Promise((_, no) => o.signal.addEventListener('abort', () => no(new Error('aborted'))));

test('a read that never ends stops with a reason', () => assert.rejects(make(hangs)('/x'), /did not answer in time, so nothing was loaded/));
test('a write that never ends does not claim that nothing happened', () => assert.rejects(make(hangs)('/x', {method: 'POST'}), /may still have been carried out/));
test('a body that never ends stops too', () => assert.rejects(make(async (p, o) => ({ok: true, status: 200, text: () => hangs(p, o)}))('/x'), /in time/));
test('answers and network errors stay as they were', async () => {
  assert.deepEqual({...await make(async () => ({ok: true, status: 200, text: async () => '{"a":1}'}))('/x')}, {a: 1});
  await assert.rejects(make(async () => { throw new Error('x'); })('/x'), /Could not reach AMLPro/);
});

function workspace(apiRaw) {
  const ctx = vm.createContext({apiRaw, AbortController, setTimeout, clearTimeout, navigator: {onLine: true},
    signedInUser: {id: 'first'}, errorText: d => d.detail});
  vm.runInContext(code, ctx);
  return ctx;
}

test('logout cancels pending reads and keeps private panels idle until login', async () => {
  const calls = [];
  const ctx = workspace((path, options) => {
    calls.push(path);
    if (path === '/api/v1/home') return hangs(path, options);
    return {ok: true, status: 200, text: async () => '{}'};
  });
  const pending = ctx.api('/api/v1/home');
  ctx.signedInUser = null;
  ctx.cancelWorkspaceReads();
  await assert.rejects(pending, /session changed/i);
  await assert.rejects(ctx.api('/api/v1/releases'), /sign in/i);
  await ctx.api('/api/v1/auth/logout', {method: 'POST'});
  await ctx.api('/api/v1/auth/me');
  await ctx.api('/api/v1/auth/mfa/enroll/start', {method: 'POST'});
  assert.deepEqual(calls, ['/api/v1/home', '/api/v1/auth/logout', '/api/v1/auth/me', '/api/v1/auth/mfa/enroll/start']);
});

test('a late success, 401 or step-up prompt cannot affect the next account', async () => {
  for (const status of [200, 401, 403]) {
    let reply;
    const ctx = workspace(() => new Promise(resolve => { reply = resolve; }));
    ctx.requestStepUp = () => assert.fail('old session requested step-up');
    ctx.showAuth = () => assert.fail('old session signed out the new one');
    const pending = ctx.api('/api/v1/home', {signal: new AbortController().signal});
    ctx.signedInUser = {id: 'second'};
    reply({status, ok: status === 200, text: async () => '{"detail":{"code":"step_up_required"},"private":"first"}'});
    await assert.rejects(pending, /session changed/i);
    assert.equal(ctx.signedInUser.id, 'second');
  }
});

test('approval from a previous session cannot retry a write as another user', async () => {
  let count = 0;
  const ctx = workspace(async () => {
    count++;
    return {status: 403, ok: false, text: async () => '{"detail":{"code":"step_up_required"}}'};
  });
  ctx.requestStepUp = async () => { ctx.signedInUser = {id: 'second'}; return true; };
  await assert.rejects(ctx.api('/api/v1/cases', {method: 'POST'}), /session changed/i);
  assert.equal(count, 1);
});
