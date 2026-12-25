'use strict';
// S1.12.05 releases, S7.15.07 campaign facts, S9.14.07 and S10.15.08 customer checks, S11.9.04 statement, S6.17.03 lead time. SYNTHETIC TEST FIXTURE values only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');
const test = require('node:test');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ctx = createContext({document: {addEventListener() {}}, window: {addEventListener() {}}, escapeHtml: esc, fmtTime: esc, netName: esc, addrLink: (n, a) => esc(a), txLink: (n, a) => esc(a), table: (h, r) => [h, ...r].map(x => x.join(' | ')).join('\n')});
for (const f of ['releases.js', 'casecampaign.js', 'customer-checks.js', 'controlcentre.js', 'workspacepolicy.js']) runInContext(read(f), ctx);
const bad = '"><img src=x onerror=alert(1)>';
const safe = out => { assert.doesNotMatch(out, /<img/); assert.doesNotMatch(out, /undefined|NaN|\[object/); return out; };

const req = o => ({id: bad, what: bad, title: bad, case_id: bad, content_sha256: bad, requested_by: bad, requested_at: bad, status: 'waiting', history: [], can_decide: false, own_request: false, ...o});
test('release list and reading: buttons only for the one who may decide', () => {
  assert.match(safe(ctx.releaseListHtml({required: false, items: [], note: bad})), /No release is required now/);
  const list = safe(ctx.releaseListHtml({required: true, items: [req(), req({status: 'refused', can_decide: true, history: [{decided_by: bad, decided_at: bad, note: bad}]})], note: bad, partial: true}));
  assert.match(list, /requires a release/); assert.match(list, /Read and decide/);
  const own = safe(ctx.releaseReadHtml({...req({own_request: true}), content: {a: bad}}, ''));
  assert.doesNotMatch(own, /data-rel-do/); assert.match(own, /your own request/);
  const waiting = safe(ctx.releaseReadHtml({...req({can_decide: true}), content: bad}, ''));
  assert.match(waiting, /data-rel-do="released"/); assert.match(waiting, /data-rel-do="refused">Refuse/);
  const released = safe(ctx.releaseReadHtml({...req({can_decide: true, status: 'released'}), content: 'x'}, ''));
  assert.doesNotMatch(released, /data-rel-do="released"/); assert.match(released, /Stop the release/);
  assert.equal(ctx.releasesUi.required(), false);
});
test('the policy page shows the rule and sends it', () => {
  const d = {can_edit: true, templates: {generic: {}}, categories: [], policy: {version: 1, jurisdiction: 'generic', always_review: [], review_score: 60, authority: '', notes: bad, external_release: true}};
  assert.match(safe(ctx.workspacePolicyUx.formHtml(d)), /id="wpRelease" checked>/);
  assert.match(ctx.workspacePolicyUx.formHtml({...d, can_edit: false, policy: {...d.policy, external_release: false}}), /id="wpRelease" disabled>/);
  assert.match(read('workspacepolicy.js'), /external_release: el\('wpRelease'\)\.checked/);
  assert.match(read('casereport.js'), /releasesUi\?\.required\(\) \? '\/report\/preview'/);
});
test('campaign facts: a missing record is not a difference', () => {
  const c = o => ({id: bad, network: [], asset: [], website: [], kind_of_incident: [], first_loss_on: null, last_loss_on: null, amounts: [], losses_without_amount: 0, not_recorded: [], ...o});
  const facts = {cases_compared: 2, common: [{kind: 'website', value: bad, cases: 2, recorded_in: 3}], common_count: 4, rule: bad, cases: [c(), c({website: [bad], first_loss_on: '1', last_loss_on: '2', amounts: [{asset: bad, entries: 2, lowest: '1', highest: '3'}], losses_without_amount: 1})]};
  const d = {case_id: 'A', cases_compared: 2, partial: false, services: [], note: '', shared: [], shared_count: 0, losses: [], case_count: 2, cases: [{id: 'A', title: 'a', steps: 0}, {id: 'B', title: bad, status: 'open', steps: 1}], facts};
  const out = safe(ctx.caseCampaignHtml(d));
  assert.match(out, /2 of the 3 that record one/); assert.match(out, /3 more are not shown/); assert.match(out, /not recorded/); assert.match(out, /1 to 3/); assert.match(out, /1 without an amount/); assert.doesNotMatch(out, /score/i);
  assert.match(ctx.caseCampaignHtml({...d, facts: {...facts, common: [], common_count: 0}}), /No network, asset, website/);
});
const check = (state, at = null) => ({state, detail: bad, at});
const item = o => ({customer: {id: bad, name: bad, reference: ''}, checks: {a: check('missing'), b: check('done', '2026-01-01T00')}, not_done: ['a'], result: 'No Direct Match Found', result_complete: false,
  facts: {networks: [bad], reasons: [bad], transfers_with_review: 0, decisions: {total: 0, rejected: 0, open: 0}, policy: {rescreen_days: 30, hold_from: bad, insufficient_action: 'review'}}, ...o});
test('customer checks: missing stands out and nothing is green', () => {
  const d = {items: [item()], check_names: {a: bad, b: 'B'}, note: bad};
  const list = safe(ctx.customerChecksHtml(d, new Set([bad])));
  assert.match(list, /b-bad">Missing/); assert.match(list, / checked>/); assert.doesNotMatch(list, /b-ok/);
  const side = safe(ctx.customerCompareHtml({...d, items: [item(), item({result: null, checks: {a: check('out_of_date'), b: check('strange')}})]}));
  assert.match(side, /Checks are not complete/); assert.match(side, /Nothing checked/); assert.match(side, /Out of date/); assert.match(side, /b-bad">Unknown/); assert.match(side, /No ranking/); assert.doesNotMatch(side, /b-ok/);
});
test('monthly statement: no records is not zero', () => {
  const none = safe(ctx.controlCentreUx.statementHtml({available: false, month: bad, first_record_at: bad, lines: []}));
  assert.match(none, /does not mean that nothing was done/); assert.doesNotMatch(none, /\b0\b/);
  const some = safe(ctx.controlCentreUx.statementHtml({available: true, unfinished: true, partly_recorded: true, first_record_at: bad, note: bad, lines: [{group: 'Cases', name: bad, count: 0}, {group: 'Cases', name: 'x', count: 2}]}));
  assert.match(some, /not finished/); assert.match(some, /Recording began/); assert.equal(some.match(/<b>Cases/g).length, 1);
});
test('lead time: not enough data, unknown order and a range', () => {
  const base = {states: {earlier: 'E', same_interval: 'order unknown'}, counts: {earlier: 1, same_interval: 1}, minimum_for_median: 5, note: bad};
  assert.match(safe(ctx.controlCentreUx.leadHtml({...base, items: []})), /Not enough data/);
  const i = o => ({address: bad, network: bad, entity_name: bad, list: bad, listed_seen_at: bad, first_sign: bad, first_sign_at: bad, state: 'earlier', days_at_least: 3, days_at_most: 9, ...o});
  const out = safe(ctx.controlCentreUx.leadHtml({...base, wallets: 2, median_days_at_least: null, items: [i(), i({state: 'same_interval', first_sign: null, days_at_least: null, days_at_most: null})]}));
  assert.match(out, /3 to 9/); assert.match(out, /order unknown/); assert.match(out, /Not enough data for a middle value/);
  assert.match(ctx.controlCentreUx.leadHtml({...base, wallets: 5, median_days_at_least: 4, items: [i()]}), /at least 4 days/);
});
test('the pages load the files once', () => {
  const html = read('index.html');
  for (const f of ['releases.js', 'customer-checks.js']) assert.equal(html.split(`src="${f}"`).length, 2, f);
  for (const id of ['ccStatement', 'ccMonth', 'ccLead']) assert.equal(html.split(`id="${id}"`).length, 2, id);
});
