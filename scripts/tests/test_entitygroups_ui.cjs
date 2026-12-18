'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/entitygroups.js'), 'utf8'), ctx);

test('dashboard escapes and shows conflicts', () => {
  const html = ctx.entityGroupsUx.dashHtml({group: {name: '<G>', kind: 'service'}, note: 'n', source_conflicts: {note: 'check'},
    summary: {members: 1, networks: ['ethereum'], sanctions_matches: 0, label_categories: {scam: 1}},
    members: [{network: 'ethereum', address: '0x<a>', basis: 'b', labels: [{label: 'L'}], sanctions: 'No match', workspace_tier: null}]});
  assert.match(html, /&lt;G>/);
  assert.match(html, /0x&lt;a>/);
  assert.match(html, /notice">check/);
  assert.match(ctx.entityGroupsUx.listHtml({groups: []}), /No groups yet/);
});
