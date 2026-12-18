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
