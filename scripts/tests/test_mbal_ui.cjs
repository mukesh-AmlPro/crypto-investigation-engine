'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/mbal.js'), 'utf8'), ctx);

test('preview shows counts, escapes, and warns when there is no licence', () => {
  const html = ctx.mbalUx.previewHtml({address_file: 'd.csv', rows: 3, rows_with_entity: 1, staged_bytes: 1048576, free_bytes: 2097152,
    columns: ['address', '<c>'], licence_or_readme: {}, networks: [['ethereum', 2]], categories: [['scam', 2]], files: [], note: 'n'});
  assert.match(html, /&lt;c>/);
  assert.match(html, /No licence or readme/);
  assert.match(html, /ethereum/);
});
