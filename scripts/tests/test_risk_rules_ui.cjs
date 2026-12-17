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

test('a draft rule can be tested on recent screenings before it is added (S6.16)', () => {
  const fs2 = require('node:fs');
  const path2 = require('node:path');
  const html = fs2.readFileSync(path2.join(__dirname, '../../frontend/index.html'), 'utf8');
  assert.match(html, /<button class="btn secondary" type="button" id="rrBacktest">Test on recent screenings<\/button>/);
  const x = {addresses_flagged: 2, addresses_in_sample: 5, hits: 3, hits_by_severity: {critical: 0, high: 3, medium: 0, low: 0},
    note: 'Replays only <recorded> transfers', sample_since: 's'};
  const out = ux.backtestHtml({draft: x, active_rules: {...x, addresses_flagged: 0, hits: 0, hits_by_severity: {critical: 0, high: 0, medium: 0, low: 0}}});
  assert.match(out, /This draft:<\/b> 2 of 5 screened address\(es\) flagged \(3 hit\(s\); critical 0, high 3/);
  assert.match(out, /Active rules today:<\/b> 0 of 5/);
  assert.match(out, /&lt;recorded>/);
});
