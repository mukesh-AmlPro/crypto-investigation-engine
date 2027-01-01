'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ctx = {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + ' || ' + r.map(x => x.join(' | ')).join(' || ')};
runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/risksimulation.js'), 'utf8'), ctx);
const bad = '<img src=x>';

test('save form asks for a name and a reason and says scoring is unchanged', () => {
  const out = ctx.riskProfileSaveHtml();
  assert.match(out, /id="simSaveName" required minlength="3"/);
  assert.match(out, /id="simSaveNote" required minlength="5"/);
  assert.match(out, /does not change how AMLPro scores/);
});

test('saved profiles list escapes names and offers run and versions', () => {
  const out = ctx.riskProfilesHtml({profiles: [{id: 'p"1', name: bad, version: 3, updated_at: '2027-01-01T10:00:00+00:00', updated_by: bad, saved_with_version: 'risk-0.6'}], note: bad});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /data-prof-run="p&#34;1" data-prof-version="3">Run/);
  assert.match(out, /data-prof-versions="p&#34;1">Versions/);
  assert.match(out, /2027-01-01 \| /);
  assert.match(ctx.riskProfilesHtml({profiles: [], note: 'n'}), /No saved profile yet/);
});

test('versions show what changed and the fingerprint', () => {
  const out = ctx.riskProfileVersionsHtml({id: 'p1', name: bad, versions: [
    {version: 2, created_at: '2027-01-01T00:00:00Z', created_by: 'a', note: bad, policy_sha256: 'abcdef0123456789', changes: [{part: 'weights', name: 'source_reliability', from: 5, to: 10}, {part: 'bands', name: 'High', from: 60, to: 55}]},
    {version: 1, created_at: '2026-12-31T00:00:00Z', created_by: 'a', note: 'first', policy_sha256: '0123', changes: []}]});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /source reliability 5 → 10; High from 60 → 55/);
  assert.match(out, /first version/);
  assert.match(out, /<code>abcdef012345<\/code>/);
  assert.match(out, /data-prof-version="1">Run/);
});

test('a run names the profile version and a model version change', () => {
  const base = {wallets: 0, version: 'risk-0.7', other_versions: 0};
  const out = ctx.riskProfileRunHtml({...base, profile: {name: bad, version: 2, policy_sha256: 'ffeeddccbbaa99', saved_with_version: 'risk-0.6', same_model_version: false}});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /version 2/);
  assert.match(out, /Saved with model version risk-0.6; the running version is risk-0.7/);
  assert.match(out, /No wallet score of the running version/);
  assert.doesNotMatch(ctx.riskProfileRunHtml({...base, profile: {name: 'x', version: 1, policy_sha256: 'a', saved_with_version: 'risk-0.7', same_model_version: true}}), /Saved with model version/);
});
