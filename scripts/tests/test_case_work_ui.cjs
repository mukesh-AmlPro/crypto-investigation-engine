'use strict';
// S9.14.05 checklists, S9.5.01 trace cost, S9.14.04 client summary, S11.9.05 throughput, S1.18.06 case search limit. SYNTHETIC TEST FIXTURE values only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');
const test = require('node:test');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const store = new Map();
const ctx = createContext({document: {addEventListener() {}}, window: {addEventListener() {}}, escapeHtml: esc, fmtTime: esc, table: (h, r) => [h, ...r].map(x => x.join(' | ')).join('\n'), signedInUser: {id: 'u1'},
  sessionStorage: {getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k)}});
for (const f of ['caseplaybooks.js', 'trace-cost.js', 'caseexplain.js', 'casequota.js', 'controlcentre.js']) runInContext(read(f), ctx);
const bad = '"><img src=x onerror=alert(1)>';
const safe = out => { assert.doesNotMatch(out, /<img/); assert.doesNotMatch(out, /undefined|NaN|\[object/); return out; };

const version = o => ({id: bad, playbook_id: 'p', version: 2, title: bad, objective: bad, steps: [bad], author_email: bad, reviewer_email: null, created_at: bad, status: 'pending', usable_by: null, review: null, can_review: false, can_add_version: false, ...o});
test('checklist library: buttons only for those who may use them', () => {
  const closed = safe(ctx.teamPlaybooksHtml({items: [version()], note: bad, partial: true}));
  assert.match(closed, /waiting for review/); assert.match(closed, /Reviewer: Super Admin/); assert.match(closed, /Only the newest versions/); assert.doesNotMatch(closed, /<button/);
  const open = safe(ctx.teamPlaybooksHtml({items: [version({can_review: true, can_add_version: true})], note: ''}));
  assert.equal(open.match(/<button/g).length, 3);
  const done = safe(ctx.teamPlaybooksHtml({items: [version({status: 'approved', usable_by: 'organisation', review: {outcome: 'approved', note: bad, by: bad, at: bad, by_author: true}})], note: ''}));
  assert.match(done, /also the author/); assert.match(done, /Usable by: organisation/);
  assert.match(ctx.teamPlaybooksHtml({items: [], note: ''}), /No checklist here yet/);
});
test('case checklist: who and when, and no buttons for a reader', () => {
  const d = {note: bad, items: [{id: bad, title: bad, version: 1, done: 1, total: 2, applied_by: bad, applied_at: bad, steps: [{step: 1, text: bad, done: true, by: bad, at: bad, note: bad, changes: 3}, {step: 2, text: 'b', done: false, by: null, at: null, note: '', changes: 0}]}]};
  const reader = safe(ctx.casePlaybooksHtml(d, false));
  assert.match(reader, /1 of 2 steps marked/); assert.match(reader, /changed 3 times/); assert.doesNotMatch(reader, /<button/);
  const editor = safe(ctx.casePlaybooksHtml(d, true));
  assert.match(editor, /data-done="0">Open again/); assert.match(editor, /data-done="1">Mark as done/);
  assert.match(ctx.casePlaybooksHtml({items: [], note: ''}, true), /No checklist on this case/);
});
test('trace cost: limits, earlier use, and no invented figure', () => {
  const most = {wallet_searches: 1, provider_requests: 1000, history_pages: 60, wallets_opened: 20, reading_seconds: 45};
  const none = safe(ctx.traceCostHtml({most, past: {runs: 0, scope: 'own', provider_requests: null, history_pages: null, wallets_opened: null}, searches_left_this_month: 0, note: bad}));
  assert.match(none, /<b>1 wallet search<\/b> \(0 left this month\)/); assert.match(none, /at most <b>1,000 provider requests/); assert.match(none, /no earlier use to show/); assert.match(none, /Provider requests \| 1,000 \| — \| — \| —/);
  const some = safe(ctx.traceCostHtml({most, past: {runs: 1, scope: 'organisation', provider_requests: {lowest: 3, middle: 4, highest: 9}, history_pages: null, wallets_opened: null}, searches_left_this_month: null, note: ''}));
  assert.match(some, /Your organisation finished 1 trace with/); assert.match(some, /1,000 \| 3 \| 4 \| 9/); assert.doesNotMatch(some, /left this month/);
});
test('client summary: warnings, versions and hostile text', () => {
  const d = {warnings: [bad], note: bad, left_out: [bad], draft: bad, saved: [{version: 1, created_by: bad, created_at: bad, text: bad, findings_changed_since: true}]};
  const editor = safe(ctx.caseExplainHtml(d, true)), reader = safe(ctx.caseExplainHtml(d, false));
  assert.match(editor, /cexSave/); assert.match(editor, /findings changed after this text/); assert.doesNotMatch(editor, /readonly/);
  assert.match(reader, / readonly/); assert.doesNotMatch(reader, /cexSave"/); safe(ctx.caseExplainFreshHtml(bad)); assert.equal(ctx.caseExplainSavedHtml([]), '');
});
test('case limit: states, form only for those who may set it', () => {
  const d = {limit: null, used: 3, running: 0, remaining: null, set_by: null, set_at: null, can_set: false, note: bad};
  const off = safe(ctx.caseQuotaHtml(d, false));
  assert.match(off, /No limit is set/); assert.doesNotMatch(off, /cqForm/); assert.match(off, /aria-pressed="false"/);
  const full = safe(ctx.caseQuotaHtml({...d, limit: 3, remaining: 0, set_by: bad, set_at: bad, can_set: true, running: 1}, true));
  assert.match(full, /The limit is reached/); assert.match(full, /cqForm/); assert.match(full, /running now: 1/); assert.match(full, /Stop counting/);
  safe(ctx.workCaseBarHtml({id: 'x', title: bad})); assert.equal(ctx.workCaseBarHtml(null), '');
});
test('the case header is sent only for the person who chose it, and only for a plain id', () => {
  const w = ctx.workCase, plain = x => JSON.parse(JSON.stringify(x));
  assert.deepEqual(plain(w.headers()), {});
  w.set({id: 'AML-1', title: 't', user: 'u1'}); assert.deepEqual(plain(w.headers()), {'X-AMLPro-Case': 'AML-1'});
  w.set({id: 'AML-1', title: 't', user: 'someone else'}); assert.deepEqual(plain(w.headers()), {});
  for (const id of ['a\r\nX: y', bad, '', 5]) { w.set({id, user: 'u1'}); assert.deepEqual(plain(w.headers()), {}); }
  store.set('amlpro_work_case', '{broken'); assert.equal(w.get(), null); w.set(null); assert.equal(store.size, 0);
  assert.match(read('app.js'), /workCase\.headers\(\)/);
});
test('throughput: few cases give no time, few people give a warning', () => {
  const d = {from_month: bad, months: [{month: bad, opened: 1, closed: 2}], time_to_close: {cases: 1, median_days: null, minimum_cases: 5}, open_now: {total: 3, waiting_for_review: 1, by_age: [{age: bad, cases: 3}], unknown_age: 1}, closed_without_usable_dates: 2, few_people: true, note: bad};
  const few = safe(ctx.controlCentreUx.throughputHtml(d));
  assert.match(few, /at least 5 are needed/); assert.match(few, /Fewer than three/); assert.match(few, /opening date not usable \| 1/); assert.match(few, /2 closed case/);
  const many = safe(ctx.controlCentreUx.throughputHtml({...d, few_people: false, closed_without_usable_dates: 0, time_to_close: {cases: 6, median_days: 1, shortest_days: 0.5, longest_days: 9}}));
  assert.match(many, /<b>1 day<\/b> is the middle value of 6 cases/); assert.doesNotMatch(many, /Fewer than three/);
});
test('the pages load the files once', () => {
  const html = read('index.html');
  for (const f of ['caseplaybooks.js', 'trace-cost.js', 'caseexplain.js', 'casequota.js']) assert.equal(html.split(`src="${f}"`).length, 2, f);
  assert.equal(html.split('id="ccThroughput"').length, 2);
});
