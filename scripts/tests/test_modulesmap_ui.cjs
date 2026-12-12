'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;')};
ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/modulesmap.js'), 'utf8'), ctx);

test('every module link points to a page that exists in the dashboard', () => {
  const pages = new Set([...html.matchAll(/data-page="(\w+)"/g)].map(m => m[1]));
  for (const m of ctx.amlproModules.list) for (const [page] of m.pages) assert.ok(pages.has(page), `${m.name}: #${page} missing`);
  assert.match(ctx.amlproModules.html(), /Your AMLPro modules/);
});
