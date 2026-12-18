'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/sharing.js'), 'utf8'), ctx);
const ux = ctx.sharingUx;
const tlp = ['clear', 'green', 'amber', 'red'];

test('no export button until a group is approved; investigators cannot approve groups', () => {
  const html = ux.bodyHtml({groups: [], tlp}, false);
  assert.doesNotMatch(html, /shExport/);
  assert.doesNotMatch(html, /shgSave/);
  assert.match(html, /No approved sharing groups yet/);
});

test('groups escape names and the Super Admin sees the approval form', () => {
  const html = ux.bodyHtml({groups: [{id: 'g1', name: '<FIU>', max_tlp: 'amber'}], tlp}, true);
  assert.match(html, /&lt;FIU> \(up to TLP:AMBER\)/);
  assert.match(html, /id="shExport"/);
  assert.match(html, /id="shgSave"/);
});
