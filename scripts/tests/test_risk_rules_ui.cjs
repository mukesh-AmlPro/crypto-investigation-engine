'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/riskrules.js'), 'utf8'), ctx);
const ux = ctx.riskRulesUx;
const r = {id: 'r1', name: '<Mixer>', categories: ['mixer'], direction: 'in', min_amount: '1', asset: 'ETH', severity: 'high', enabled: true};

test('rule conditions read as plain sentences', () => {
  assert.equal(ux.describe(r), 'received from mixer, at least 1 ETH');
  assert.equal(ux.describe({...r, direction: 'both', min_amount: null, asset: ''}), 'received from or sent to mixer, any amount');
});

test('list escapes names and hides edit buttons from investigators', () => {
  const ro = ux.listHtml({items: [r], can_edit: false});
  assert.match(ro, /&lt;Mixer>/);
  assert.doesNotMatch(ro, /data-rr=/);
  assert.match(ux.listHtml({items: [r], can_edit: true}), /data-rr="toggle"/);
  assert.match(ux.listHtml({items: [], can_edit: true}), /Start from a template/);
});
