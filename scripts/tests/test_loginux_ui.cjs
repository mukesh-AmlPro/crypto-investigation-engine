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
