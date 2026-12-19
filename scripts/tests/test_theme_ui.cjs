'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function run(saved) {
  const cls = new Set();
  let ready;
  const btn = {textContent: '', title: '', addEventListener() {}};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/theme.js'), 'utf8'), {
    localStorage: {getItem: () => saved, setItem() {}},
    document: {addEventListener: (_, f) => { ready = f; }, querySelector: () => ({insertAdjacentHTML() {}}), getElementById: () => btn,
      body: {classList: {toggle: (c, on) => (on ? cls.add(c) : cls.delete(c)), contains: c => cls.has(c)}}}
  });
  ready();
  return cls.has('light');
}

test('dark enterprise theme is the default and a saved choice wins', () => {
  assert.equal(run(null), false);
  assert.equal(run('light'), true);
  assert.equal(run('dark'), false);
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
