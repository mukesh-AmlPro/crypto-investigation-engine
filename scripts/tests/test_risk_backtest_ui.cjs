'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ctx = {document: {addEventListener() {}}, escapeHtml: esc, table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')};
const source = fs.readFileSync(path.join(__dirname, '../../frontend/risksimulation.js'), 'utf8');
runInNewContext(source, ctx);
const bad = '<img src=x>';
const result = {judged: 3, version: bad, note: bad, why_no_share: bad, fixed: 1, broken: 1, uncertain: 1, other_versions: 1, unreadable: 0,
  running_policy: {match: 2, match_percent: null}, candidate_policy: {match: 2, match_percent: null, higher: 1, lower: 0, insufficient: 0},
  examples: [{address: bad, network: 'bitcoin', stored_band: 'Medium', human_band: 'High', running_band: 'Medium', running_score: 40, candidate_band: 'High', candidate_score: null}]};

test('backtest result states matches, direction, examples and limits without raw HTML', () => {
  const out = ctx.riskBacktestHtml(result);
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /<b>3<\/b> judged wallets/);
  assert.match(out, /confirmed on 2; this policy on 2\./);
  assert.match(out, /higher than people on 1, lower on 0\./);
  assert.match(out, /newly matches 1 and no longer matches 1/);
  assert.match(out, /No share shown/);
  assert.match(out, /Medium \| High \| Medium/);
  assert.match(out, /\(-\)/);
  assert.match(out, /1 uncertain/);
  assert.match(out, /1 judged wallets of another version/);
});

test('shares are shown only when the server gives them', () => {
  const out = ctx.riskBacktestHtml({...result, why_no_share: undefined, running_policy: {match: 4, match_percent: 80}, candidate_policy: {...result.candidate_policy, match: 5, match_percent: 100, insufficient: 2}});
  assert.match(out, /on 4 \(80%\); this policy on 5 \(100%\)/);
  assert.match(out, /too little data on 2/);
  assert.doesNotMatch(out, /No share shown/);
});

test('no judged wallet yet and profile header', () => {
  const out = ctx.riskBacktestHtml({judged: 0, version: 'risk-x', other_versions: 2, note: 'n', examples: [],
    profile: {name: bad, version: 3, policy_sha256: 'abcdef1234567890'}});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /No wallet score of version risk-x has a final judgement/);
  assert.match(out, /Profile &#60;img src=x&#62;, version 3/);
  assert.match(out, /abcdef123456</);
});

test('form and saved profiles offer the backtest and the page calls both endpoints', () => {
  assert.match(ctx.riskSimulationFormHtml({weights: {sanctions: 25}, bands: {Medium: 25, High: 60, Critical: 90}}), /id="simBacktest">Check against reviews/);
  assert.match(ctx.riskProfilesHtml({profiles: [{id: 'p1', name: 'n', version: 2, updated_at: '2027-01-01', updated_by: 'u', saved_with_version: 'v'}]}),
    /data-prof-backtest="p1" data-prof-version="2">Check against reviews/);
  assert.match(source, /\/api\/v1\/risk-models\/awrm\/backtest/);
  assert.match(source, /\/versions\/\$\{encodeURIComponent\(b\.dataset\.profVersion\)\}\/backtest/);
});
