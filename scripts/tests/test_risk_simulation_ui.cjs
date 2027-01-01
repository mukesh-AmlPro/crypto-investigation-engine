'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ctx = {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')};
runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/risksimulation.js'), 'utf8'), ctx);
const bad = '<img src=x>';
const running = {weights: {sanctions: 25, exposure: 20, [bad]: 5}, bands: {Medium: 25, High: 60, Critical: 90}};
const result = {wallets: 3, version: bad, same_band: 1, partial: true, other_versions: 2, unreadable: 1, uncertain: 1, uncertain_note: bad, note: bad,
  before: {Medium: 2, Critical: 1}, after: {High: 2, Critical: 1}, moved: [{from: bad, to: 'High', wallets: 2}],
  examples: [{address: bad, network: 'bitcoin', assessed_at: '2026-12-31T00:00:00+00:00', from: 'Medium', to: 'High', score_before: 40, score_after: null}],
  reproduced: {same_band: 3, different_band: 0, note: bad}};

test('form is prefilled with the running policy and escapes names', () => {
  const out = ctx.riskSimulationFormHtml(running);
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /data-sim-weight="sanctions" value="25"/);
  assert.match(out, /data-sim-band="Critical" value="90"/);
  assert.match(out, /type="submit">Simulate/);
});

test('result lists moves, examples, the reproduction check and limits', () => {
  const out = ctx.riskSimulationHtml(result);
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /1 keep their band/);
  assert.match(out, /2 from .* to High/);
  assert.match(out, /Only the newest records/);
  assert.match(out, /3 stored bands reproduced, 0 not/);
  assert.match(out, /1 uncertain/);
  assert.match(out, /2 wallets scored with another version, 1 unreadable/);
  assert.match(out, /2026-12-31 \| Medium/);
  assert.match(out, /\(-\)/);
});

test('nothing stored for the running version', () => {
  const out = ctx.riskSimulationHtml({wallets: 0, version: 'risk-x', other_versions: 4});
  assert.match(out, /No wallet score of the running version risk-x/);
  assert.match(out, /4 wallets were scored with an older version/);
});

test('policy is read from the form as numbers', () => {
  const inputs = [{dataset: {simWeight: 'sanctions'}, value: '40'}, {dataset: {simBand: 'High'}, value: '55.5'}];
  const form = {querySelectorAll: sel => inputs.filter(i => (sel.includes('weight') ? i.dataset.simWeight : i.dataset.simBand))};
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.riskSimulationPolicy(form))), {candidate: {weights: {sanctions: 40}, bands: {High: 55.5}}});
});
