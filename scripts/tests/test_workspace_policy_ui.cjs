'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/workspacepolicy.js'), 'utf8'), ctx);
const ux = ctx.workspacePolicyUx;
const d = {policy: {version: 0, jurisdiction: 'generic', review_score: 60, always_review: ['mixer'], retention_years: null,
  authority: '<FIU>', notes: ''}, templates: {generic: {}, in: {}}, categories: ['mixer', 'scam']};

test('investigators see the policy read-only, with no save button', () => {
  const html = ux.formHtml({...d, can_edit: false});
  assert.match(html, /Only the Super Admin can change this policy/);
  assert.doesNotMatch(html, /wpSave/);
  assert.match(html, /&lt;FIU>/);
  assert.match(html, /value="mixer" checked disabled/);
});

test('the Super Admin gets an editable form', () => {
  const html = ux.formHtml({...d, can_edit: true});
  assert.match(html, /id="wpSave"/);
  assert.match(html, /not saved yet, using the generic template/);
});

test('S7.23 policy form shows the Travel Rule reference of the chosen template', () => {
  const base = {policy: {jurisdiction: 'generic', version: 0, review_score: 60, always_review: [], authority: 'x', notes: ''},
    templates: {generic: {}, us: {}}, categories: [], can_edit: false, travel_rule: {us: {name: 'US rule'}}};
  assert.match(ux.travelHtml(base, 'generic'), /No Travel Rule reference is kept for this template/);
  assert.match(ux.travelHtml(base, 'toString'), /No Travel Rule reference/);  // inherited names are not references
  ctx.travelRuleHtml = t => `REF:${t.name}`;
  assert.equal(ux.travelHtml(base, 'us'), 'REF:US rule');
  assert.match(ux.formHtml({...base, policy: {...base.policy, jurisdiction: 'us'}}), /id="wpTravel">REF:US rule/);
  delete ctx.travelRuleHtml;
});
