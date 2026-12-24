const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function ui() {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  return ctx.caseMembersUi;
}

const base = {note: 'a lead, not a finding', case_priority: 'medium', options: {},
  signals: {last_payment_on: '2026-12-20', days_since_last_payment: 4, last_payment_source: 'client_intake', linked_wallets: 1,
    linked_transactions: 2, loss_entries: {confirmed: 1, estimated: 2, unknown: 0}, preservation_drafts: 0},
  gaps: [{code: 'no_scope', text: 'No investigation scope recorded'}, {code: 'time_sensitive_no_preservation', text: 'Recent <b>payments</b>'}],
  suggestion: {priority: 'critical', route: 'preservation_first', reasons: ['Last payment 4 day(s) ago'], rules: '7 days or fewer: critical'}};

test('triage shows signals, gaps, the suggestion as a lead and escapes text', () => {
  const html = ui().triageHtml({...base, current: null, decisions: []});
  assert.match(html, /Last payment 2026-12-20 \(4 day\(s\) ago, from client intake\)/);
  assert.match(html, /1 wallet\(s\), 2 transaction\(s\) linked · loss entries: 1 confirmed, 2 estimated, 0 unknown · 0 preservation draft\(s\)/);
  assert.match(html, /data-triage-gap="no_scope">No investigation scope recorded/);
  assert.match(html, /Recent &lt;b&gt;payments&lt;\/b&gt;/);
  assert.match(html, /Suggested \(rule-based lead\)<\/b>: Critical · Preservation first/);
  assert.match(html, /No triage decision recorded yet/);
  assert.match(html, /<option value="critical" selected>/);
  assert.match(html, /<option value="preservation_first" selected>/);
  assert.match(html, /Set the case priority \(now Medium\)/);
  assert.match(html, /Record triage V1/);
  assert.doesNotMatch(html, /<b>payments/);
});

test('decision shows an override, earlier versions and no gaps message', () => {
  const v2 = {version: 2, priority: 'high', route: 'investigate', reason: 'Account <i>frozen</i>', overrode_suggestion: true,
    suggested_priority: 'critical', suggested_route: 'preservation_first', created_at: '2026-12-24T09:00:00Z', created_by: 'a@example.test'};
  const v1 = {version: 1, priority: 'medium', route: 'need_more_information', reason: 'Waiting for intake', created_at: '2026-12-20T09:00:00Z', created_by: 'b@example.test'};
  const html = ui().triageHtml({...base, gaps: [], signals: {loss_entries: {}}, current: v2, decisions: [v2, v1]});
  assert.match(html, /No payment date on record/);
  assert.match(html, /No gaps found in the case records/);
  assert.match(html, /Decision V2<\/b>: High · Investigate — Account &lt;i&gt;frozen&lt;\/i&gt;/);
  assert.match(html, /differs from suggestion \(Critical · Preservation first\)/);
  assert.match(html, /V1 · Medium · Need more information · 2026-12-20 by b@example.test: Waiting for intake/);
  assert.match(html, /<option value="high" selected>/);
  assert.match(html, /Record triage V3/);
});

test('triage body sends the chosen values', () => {
  const vals = {'t-priority': 'high', 't-route': 'investigate', 't-reason': 'Client confirmed the dates'};
  const body = ui().triageBody(r => vals[r], false);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(body)), {priority: 'high', route: 'investigate', reason: 'Client confirmed the dates', apply_to_case: false});
});
