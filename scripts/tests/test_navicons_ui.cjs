'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const ctx = {document: {readyState: 'loading', addEventListener() {}}};
vm.runInNewContext(read('navicons.js'), ctx);

test('every sidebar link has an icon', () => {
  const hrefs = [...read('index.html').matchAll(/<nav class="nav"[^>]*>([\s\S]*?)<\/nav>/g)]
    .flatMap(m => [...m[1].matchAll(/href="#([A-Za-z]+)"/g)].map(x => x[1]));
  assert.ok(hrefs.length > 20);
  const missing = hrefs.filter(h => !ctx.navIconsUx.keys.includes(h));
  assert.deepEqual(missing, []);
});

test('licences for the icon set and the font are shipped', () => {
  assert.match(read('vendor-licenses/lucide-ISC.txt'), /ISC License/);
  assert.match(read('vendor-licenses/inter-OFL.txt'), /Open Font License/);
  assert.ok(fs.statSync(path.join(__dirname, '../../frontend/fonts/inter-latin-wght-normal.woff2')).size > 10000);
});

test('workspace guide is English only, expandable and keyboard-accessible', () => {
  const shell = read('shell.js');
  assert.match(shell, /<details id="workspaceGuide">/);
  assert.match(shell, /<summary id="workspaceGuideSummary" aria-controls="workspaceGuideContent">/);
  assert.match(shell, /id="workspaceGuideContent" role="region" aria-labelledby="workspaceGuideSummary"/);
  assert.match(shell, /<section aria-label="Workspace guide">/);
  assert.doesNotMatch(shell, /lang="hi"/);  // owner decision 2026-12-17: Hindi removed
  assert.match(shell, /Press \/ to focus global search/);
  assert.match(shell, /aria-controls="workspaceGuideContent">Workspace guide<\/summary>/);
  assert.match(shell, /Press Escape to close an open transaction drawer/);
  assert.match(shell, /tab to move between controls and Enter or Space to activate them/i);
  assert.match(shell, /button to switch between light and dark themes/i);
  assert.match(shell, /grid-template-columns:minmax\(0,1fr\)/);
  assert.match(shell, /summary:focus-visible/);
});

test('no stylesheet or script ships a leftover merge marker', () => {
  const fs2 = require('node:fs'), dir = require('node:path').join(__dirname, '../../frontend');
  for (const f of fs2.readdirSync(dir).filter(x => /\.(css|js|html)$/.test(x)))
    assert.doesNotMatch(fs2.readFileSync(require('node:path').join(dir, f), 'utf8'), /^(<{7}|\|{7}|>{7})( |$)/m, f);
});

test('older buttons without a class are styled more weakly than any component rule', () => {
  const css = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/enterprise.css'), 'utf8');
  assert.match(css, /:where\(\.main\) :where\(button:not\(\[class\]\),button\.secondary:not\(\.btn\)\)\{border:1px solid/);
  assert.match(css, /header\.top>div:not\(\.topright\)\{min-width:0;flex:1 1 0\}/);
});
