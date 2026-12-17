'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/loginux.js'), 'utf8');

function el(extra = {}) {
  const listeners = {};
  const classes = new Set(extra.hidden ? ['hidden'] : []);
  return Object.assign({ value: '', dataset: {}, disabled: false, children: [], listeners,
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) },
    addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); }, fire(t) { (listeners[t] || []).forEach(f => f({})); },
    setAttribute(k, v) { this[k] = v; } }, extra);
}

function load(els) {
  const ctx = { document: { getElementById: id => els[id] || null, addEventListener() {}, createElement: () => el(), querySelector: () => null },
    setTimeout: () => 0, fetch: async () => ({ json: async () => ({}) }), MutationObserver: function () { this.observe = () => {}; } };
  ctx.atob = value => Buffer.from(value, 'base64').toString('binary');
  ctx.btoa = value => Buffer.from(value, 'binary').toString('base64');
  runInNewContext(source, ctx);
  return ctx.loginUx;
}

test('reset button stays disabled until every password rule passes', () => {
  const rules = ['len', 'upper', 'lower', 'digit', 'match'].map(r => el({ dataset: { rule: r } }));
  const els = { resetPassword: el(), resetPassword2: el(), pwRules: el({ children: rules }), resetSubmit: el() };
  load(els).passwordRules();
  assert.equal(els.resetSubmit.disabled, true);
  els.resetPassword.value = 'Weak1'; els.resetPassword.fire('input');
  assert.equal(els.resetSubmit.disabled, true);
  assert.equal(rules[1].classList.contains('ok'), true);
  els.resetPassword.value = 'Strong-Pass-2026'; els.resetPassword2.value = 'Strong-Pass-2026'; els.resetPassword2.fire('input');
  assert.equal(els.resetSubmit.disabled, false);
  els.resetPassword2.value = 'Strong-Pass-2027'; els.resetPassword2.fire('input');
  assert.equal(els.resetSubmit.disabled, true);
});

test('six typed or pasted digits submit the code form once; recovery codes are left alone', () => {
  let submitted = 0;
  const form = { requestSubmit: () => { submitted += 1; } };
  const input = el();
  load({}).codeField(input, form);
  input.value = '123 45'; input.fire('input');
  assert.equal(submitted, 0);
  input.value = '123-456'; input.fire('input');
  assert.equal(input.value, '123456');
  assert.equal(submitted, 1);
  input.value = '123456'; input.fire('input');
  assert.equal(submitted, 1, 'no double submit');
  const rec = el(); load({}).codeField(rec, form);
  rec.value = 'abcd-efgh-1234'; rec.fire('input');
  assert.equal(rec.value, 'abcd-efgh-1234');
  assert.equal(submitted, 1);
});

test('method tabs appear only when email sign-in is set up', () => {
  const els = { authTabs: el({ hidden: true }), loginForm: el(), codeForm: el({ hidden: true }), authScreen: el(), tabPassword: el(), tabCode: el() };
  const ux = load(els);
  ux.syncTabs();
  assert.equal(els.authTabs.classList.contains('hidden'), true);
  ux.setEmailCode(true); ux.syncTabs();
  assert.equal(els.authTabs.classList.contains('hidden'), false);
  assert.equal(els.tabPassword['aria-selected'], 'true');
});


test('passkey registration options and credential response use WebAuthn base64url encoding', async () => {
  const utils = load({}).passkeyTest;
  const decoded = utils.prepareRegistrationOptions({
    challenge: 'AQID', user: { id: 'BAUG', name: 'investigator@example.test' },
    excludeCredentials: [{ id: 'BwgJ', type: 'public-key' }]
  });
  assert.deepEqual(Array.from(decoded.challenge), [1, 2, 3]);
  assert.deepEqual(Array.from(decoded.user.id), [4, 5, 6]);
  assert.deepEqual(Array.from(decoded.excludeCredentials[0].id), [7, 8, 9]);
  assert.equal(utils.encodeBase64url(Uint8Array.from([251, 255])), '-_8');
  const credential = utils.serializeRegistrationCredential({
    id: 'synthetic-test-credential', rawId: Uint8Array.from([1, 2, 3]).buffer, type: 'public-key',
    response: { clientDataJSON: Uint8Array.from([4, 5]).buffer, attestationObject: Uint8Array.from([6, 7]).buffer, getTransports: () => ['internal'] },
    getClientExtensionResults: () => ({})
  });
  assert.equal(credential.rawId, 'AQID');
  assert.equal(credential.response.clientDataJSON, 'BAU');
  assert.equal(credential.response.attestationObject, 'Bgc');
  assert.deepEqual(credential.response.transports, ['internal']);
});

test('passkey manager reports unavailable configuration without inventing origins', async () => {
  const utils = load({}).passkeyTest;
  const manager = utils.createPasskeyManager({
    apiCall: async () => { const error = new Error('Passkeys are not configured for this server'); error.status = 503; throw error; },
    credentials: { create: async () => null }, confirmRemove: () => true
  });
  await manager.refresh();
  assert.equal(manager.state.status, 'unavailable');
  assert.match(manager.state.message, /not configured for this server/);
  assert.doesNotMatch(manager.state.message, /https?:\/\/|RP ID|origin/i);
});

test('passkey registration uses session API flow; unsupported browser and declined removal do not mutate', async () => {
  const utils = load({}).passkeyTest;
  const calls = [];
  const apiCall = async (path, options = {}) => {
    calls.push({ path, options });
    if (path.endsWith('/passkeys')) return { passkeys: [{ id: 'synthetic-id', name: 'Test key', created_at: '2026-01-02T00:00:00Z', last_used_at: null }] };
    if (path.endsWith('/registration/options')) return { challenge_id: 'synthetic-challenge', options: { challenge: 'AQID', user: { id: 'BAUG' }, excludeCredentials: [] } };
    if (path.endsWith('/registration/verify')) return { status: 'registered' };
    return {};
  };
  const unsupported = utils.createPasskeyManager({ apiCall, credentials: null, confirmRemove: () => true });
  await assert.rejects(unsupported.register('Browser key'), /does not support/);
  assert.equal(calls.length, 0);

  const credentialApi = { create: async options => {
    assert.deepEqual(Array.from(options.publicKey.challenge), [1, 2, 3]);
    return { id: 'synthetic-key', rawId: Uint8Array.from([1]).buffer, type: 'public-key',
      response: { clientDataJSON: Uint8Array.from([2]).buffer, attestationObject: Uint8Array.from([3]).buffer } };
  } };
  const manager = utils.createPasskeyManager({ apiCall, credentials: credentialApi, confirmRemove: () => false });
  await manager.register('Browser key');
  assert.equal(manager.state.status, 'ready');
  assert.equal(calls.filter(call => call.path.endsWith('/registration/options')).length, 1);
  assert.equal(calls.filter(call => call.path.endsWith('/registration/verify')).length, 1);
  assert.equal(calls.filter(call => call.path.endsWith('/passkeys')).length, 1);
  assert.equal(await manager.remove('synthetic-id', 'Test key'), false);
  assert.equal(calls.some(call => call.options.method === 'DELETE'), false);
});


test('scoped token manager requests only supported read scopes and keeps the one-time secret out of list metadata', async () => {
  const managerApi = load({}).tokenTest.createScopedTokenManager;
  const calls = [];
  const apiCall = async (path, options = {}) => {
    calls.push({path, options});
    if (path === '/api/v1/tokens' && !options.method) return {items: [
      {id: 'synthetic-token-id', name: 'CLI fixture', scopes: ['wallet:read'], created_at: 'synthetic-date',
       expires_at: 'synthetic-expiry', last_used_at: null, revoked_at: null, token: 'SHOULD_NOT_BE_STORED'}
    ]};
    if (path === '/api/v1/tokens' && options.method === 'POST') return {
      id: 'synthetic-token-id', name: 'CLI fixture', scopes: ['wallet:read'], expires_at: 'synthetic-expiry',
      token: 'amlpro_at_SYNTHETIC_TEST_SECRET'
    };
    return {};
  };
  const manager = managerApi({apiCall, confirmRevoke: () => false});
  await manager.refresh();
  assert.equal(manager.state.items[0].token, undefined);
  await manager.create({name: 'CLI fixture', scopes: ['wallet:read'], expiresInDays: 30});
  const post = calls.find(call => call.options.method === 'POST');
  assert.deepEqual(JSON.parse(post.options.body), {name: 'CLI fixture', scopes: ['wallet:read'], expires_in_days: 30});
  assert.equal(manager.state.oneTimeSecret, 'amlpro_at_SYNTHETIC_TEST_SECRET');
  assert.equal(manager.state.items[0].token, undefined);
  assert.equal(manager.state.items[0].id, 'synthetic-token-id');
  await assert.rejects(manager.create({name: 'Second token', scopes: ['trace:read'], expiresInDays: 7}), /Clear the existing one-time token/);
  assert.equal(calls.filter(call => call.options.method === 'POST').length, 1, 'do not replace an undisclosed token');
  manager.dismissSecret();
  assert.equal(manager.state.oneTimeSecret, '');
});

test('scoped token manager rejects invalid scope/expiry and requires confirmation to revoke', async () => {
  const managerApi = load({}).tokenTest.createScopedTokenManager;
  const calls = [];
  const apiCall = async (path, options = {}) => {
    calls.push({path, options});
    if (!options.method) return {items: [{id: 'synthetic-id', name: 'Read token', scopes: ['trace:read'], revoked_at: null}]};
    if (options.method === 'POST') return {id: 'new', name: 'Read token', token: 'amlpro_at_SYNTHETIC'};
    return {status: 'revoked'};
  };
  let confirms = 0;
  const manager = managerApi({apiCall, confirmRevoke: () => { confirms += 1; return confirms > 1; }});
  await assert.rejects(manager.create({name: 'Bad', scopes: ['admin:write'], expiresInDays: 30}), /supported read-only scopes/);
  await assert.rejects(manager.create({name: 'Bad', scopes: ['wallet:read'], expiresInDays: 91}), /between 1 and 90 days/);
  assert.equal(calls.length, 0);
  await manager.refresh();
  assert.equal(await manager.revoke('synthetic-id', 'Read token'), false);
  assert.equal(calls.some(call => call.options.method === 'DELETE'), false);
  assert.equal(await manager.revoke('synthetic-id', 'Read token'), true);
  assert.ok(calls.some(call => call.path === '/api/v1/tokens/synthetic-id' && call.options.method === 'DELETE'));
});

test('scoped token account UI documents one-time display and supported scopes', () => {
  assert.match(source, /One-time bearer token/);
  assert.match(source, /Copy this token now\. It is shown once/);
  assert.match(source, /wallet:read/);
  assert.match(source, /trace:read/);
  assert.doesNotMatch(source, /localStorage\.setItem\([^,]*token/i);
});
