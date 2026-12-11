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
