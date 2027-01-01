// S12.16: the page never turns open work into accepted, says what the record lacks, and shows text of the tracker as text.
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const root = path.join(__dirname, '..', '..', 'frontend'), read = f => fs.readFileSync(path.join(root, f), 'utf8'), BAD = '"><img src=x onerror=alert(1)>';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const ctx = {console, document: {addEventListener() {}}, escapeHtml: esc, fmtTime: t => 'T' + t, table: (h, r) => r.length ? `<table>${r.map(x => '<tr><td>' + x.join('</td><td>') + '</td></tr>').join('')}</table>` : 'No records'};
ctx.globalThis = ctx; vm.createContext(ctx); vm.runInContext(read('releaseregister.js'), ctx);
const {html, row, decisionHtml, formHtml} = ctx.releaseRegisterUi;
const entry = (extra = {}) => ({id: 'S1.1', section: 'S1', title: 'Sign-in', status: 'CODE COMPLETE', need: 'person', next: 'Owner checks', evidence: 'Tests pass on 2026-12-20', evidence_length: 24, pull_requests: [765], flags: [], decision: null, version: 'v', ...extra});
const data = (extra = {}) => ({updated: '2026-12-25', total: 2, note: 'n', need_counts: {none: 0, person: 1, work: 1, waiting: 0}, decided_here: 0, sections: {S1: 'Platform'}, entries: [entry(), entry({id: 'S1.2', need: 'work', status: 'IN PROGRESS'})], release: [{topic: 'Legal', id: 'S12.3', status: 'IN PROGRESS', gaps: ['Status is not ACCEPTED']}, {topic: 'Legal', id: 'S1.14', status: 'ACCEPTED', gaps: []}], deferred: [], ...extra});

test('an entry says who comes next, and only the tracker word accepted is shown as accepted', () => {
  assert.match(row(entry()).join('|'), /A person checks/); assert.match(row(entry({need: 'work'})).join('|'), /Work open/); assert.doesNotMatch(row(entry()).join('|'), />Accepted</); assert.match(row(entry({need: 'none'})).join('|'), /b-ok">Accepted/);
  assert.match(row(entry(), {S1: 'Platform'})[1], /Platform/); assert.match(row(entry({flags: ['no evidence is written down'], evidence: '', evidence_length: 0})).join('|'), /Record<\/span>.*no evidence.*none written down/s);
  assert.match(row(entry()).join('|'), /pull\/765"[^>]*>#765/);
});
test('the release list says what is missing and cannot allow a release', () => {
  const h = html(data()); assert.match(h, /1 of 2<\/b> points have no acceptance.*cannot allow a release/); assert.match(h, /Tracker of <b>2026-12-25/); assert.match(h, /id="relrTable"/);
  assert.match(html(data({release: [{topic: 'x', id: 'S1.1', status: 'ACCEPTED', gaps: []}]})), /still needs your own decision/);
});
test('a decision shows the person, the reason and whether the entry has changed', () => {
  const d = {decision: 'not_accepted', note: BAD, decided_by: BAD, decided_at: '1', entry_changed_since: true}, h = decisionHtml(entry({decision: d}));
  assert.match(h, /Not accepted/); assert.match(h, /changed since/); assert.doesNotMatch(h, /<img/); assert.doesNotMatch(decisionHtml(entry()), /ccepted/);
  const f = formHtml(entry()); assert.match(f, /<option value="">Choose/); assert.match(f, /required/); assert.doesNotMatch(f, /selected/);
});
test('hostile text stays text, and the page is wired', () => {
  assert.doesNotMatch(html(data({updated: BAD, note: BAD, sections: {S1: BAD}, entries: [entry({id: BAD, title: BAD, next: BAD, evidence: BAD, evidence_length: 999, flags: [BAD], status: BAD, need: BAD, pull_requests: [BAD]})], release: [{topic: BAD, id: BAD, status: BAD, gaps: [BAD]}], deferred: [{id: BAD, title: BAD, next: BAD, deferred_reason: BAD}]})), /<img/);
  const page = read('index.html'); for (const id of ['relrCard', 'relrOut', 'relrRefresh', 'relrcsv', 'relrjson']) assert.match(page, new RegExp(`id="${id}"`)); assert.ok(page.includes('src="releaseregister.js"'));
});
test('the four completion measures stay apart and never claim launch readiness while a gate fails', () => {
  const {metricsHtml} = ctx.releaseRegisterUi;
  const m = {canonical_roadmap_completion: {pct: 85.73, denominator: 213, definition: 'weighted'}, granular_feature_coverage: {pct: 81.15, accepted_pct: 2.09, numerator: 155, denominator: 191, definition: 'features'},
    production_acceptance: {pct: 22.48, numerator: 125, denominator: 556, parents_pct: 47.89, definition: 'accepted'},
    commercial_launch_readiness: {pct: 13.33, passed: 2, gates: 15, ready: false, definition: 'gates'},
    history: {baseline_date: '2026-12-31', baseline_canonical_pct: 69.3, denominator_note: 'stays 213'}};
  const h = metricsHtml(m);
  for (const label of ['Canonical roadmap completion', 'Granular feature coverage', 'Production acceptance', 'Commercial launch readiness']) assert.ok(h.includes(label), label);
  assert.match(h, /Not launch-ready<\/span> 2 of 15 critical launch gates pass/); assert.doesNotMatch(h, /Every launch gate passes/);
  assert.match(metricsHtml({...m, commercial_launch_readiness: {...m.commercial_launch_readiness, ready: true}}), /Every launch gate passes/);
  assert.match(h, /Baseline 2026-12-31: 69.3%/); assert.equal(metricsHtml(null), '');
  assert.doesNotMatch(metricsHtml({...m, history: {...m.history, denominator_note: BAD}}), /<img/);
  assert.match(html(data({completion_metrics: m})), /Four completion measures/);
});
