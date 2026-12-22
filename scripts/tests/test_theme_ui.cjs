'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function run(saved, blocked = false) {
  const cls = new Set();
  let ready;
  const btn = {
    setAttribute(name, value) { this[name] = value; },
    addEventListener(event, handler) { this[event] = handler; }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/theme.js'), 'utf8'), {
    localStorage: {
      getItem(key) {
        if (blocked) throw new Error('Storage unavailable');
        return key === 'amlpro_theme' ? saved : null;
      },
      setItem(key, value) {
        if (blocked) throw new Error('Storage unavailable');
        if (key === 'amlpro_theme') saved = value;
      }
    },
    document: {addEventListener: (_, f) => { ready = f; }, querySelector: () => ({insertAdjacentHTML() {}}), getElementById: () => btn,
      body: {classList: {toggle: (c, on) => (on ? cls.add(c) : cls.delete(c)), contains: c => cls.has(c)}}}
  });
  ready();
  return {btn, light: () => cls.has('light'), saved: () => saved};
}

test('dark enterprise theme is the default and a saved choice wins', () => {
  assert.equal(run(null).light(), false);
  assert.equal(run('light').light(), true);
  assert.equal(run('dark').light(), false);
  assert.equal(run('invalid').light(), false);
});

test('light toggle exposes its state and remembers both choices across reloads', () => {
  const page = run(null);
  assert.equal(page.btn['aria-pressed'], 'false');
  page.btn.click();
  assert.equal(page.light(), true);
  assert.equal(page.btn['aria-pressed'], 'true');
  assert.equal(page.saved(), 'light');
  const restored = run(page.saved());
  assert.equal(restored.btn['aria-pressed'], 'true');
  restored.btn.click();
  assert.equal(restored.light(), false);
  assert.equal(restored.btn['aria-pressed'], 'false');
  assert.equal(restored.saved(), 'dark');
  assert.equal(run(restored.saved()).light(), false);
});

test('manual switching still works when storage is unavailable', () => {
  const page = run('light', true);
  assert.equal(page.light(), false);
  page.btn.click();
  assert.equal(page.light(), true);
  page.btn.click();
  assert.equal(page.light(), false);
});

test('light theme stylesheet is linked after the other stylesheets', () => {
  const html = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
  const links = [...html.matchAll(/<link rel="stylesheet" href="([^"]+)"/g)].map(m => m[1]);
  assert.equal(links.at(-1), 'light.css');
});

test('public pages load the light website stylesheet after their own styles', () => {
  for (const f of ['home.html', 'products.html', 'legal.html', 'report.html']) {
    const html = fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
    const at = html.indexOf('site-light.css');
    assert.ok(at > html.lastIndexOf('</style>') && at < html.indexOf('</head>'), f);
  }
});

test('enterprise design system is linked before the light theme', () => {
  const html = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
  const links = [...html.matchAll(/<link rel="stylesheet" href="([^"]+)"/g)].map(m => m[1]);
  assert.ok(links.indexOf('enterprise.css') > links.indexOf('workspace.css') && links.indexOf('enterprise.css') < links.indexOf('light.css'));
  const css = fs.readFileSync(path.join(__dirname, '../../frontend/enterprise.css'), 'utf8');
  assert.match(css, /body:not\(\.light\)\{/);
});
