// S10.14.02, S10.10, S9.10.01, S13.5: the cards of these four features. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = createContext({escapeHtml, fmtTime: v => v, table: (h, r) => `<table>${h.join()}${r.flat().join('|')}</table>`, document: {addEventListener() {}, getElementById: () => null}});
for (const f of ['casenotices.js', 'knowledgegraph.js', 'playbookauto.js', 'report-correction.js', 'reportcorrections.js']) runInContext(read(f), ctx);
const evil = '<img src=x onerror=alert(1)>', bad = 'javascript:alert(1)';
const safe = h => { assert.doesNotMatch(h, /<img|href="javascript/); assert.doesNotMatch(h, /undefined|NaN|\[object/); return h; };

// notices
const copy = {id: 'a"' + evil, observed_at: evil, filename: evil, sha256: evil, complete: false, available: false, added_by: evil};
let html = safe(ctx.caseNoticesUi.listHtml({notices: [{url: bad, title: evil, copies: [copy, {...copy, complete: true}]}, {url: 'https://a.example/', title: 'One', copies: [copy]}], note: evil}));
assert.match(html, /incomplete, file deleted/); assert.equal((html.match(/data-notice-form/g) || []).length, 1); assert.match(html, /Add a second copy/);
const cmp = {status: 'changed', change_count: 3, moved_lines: 1, first: copy, second: copy, warning: evil, note: evil, named: {new: [{kind: 'wallet', reference: evil}], gone: [], complete: false},
  changes: [{kind: 'added', before: null, after: {line: 1, lines: 1, text: evil, cut: false}}, {kind: 'changed', before: {line: 2, lines: 3, text: 'a\nb', cut: true}, after: {line: 1, lines: 1, text: 'c', cut: false}}]};
html = safe(ctx.caseNoticesUi.compareHtml(cmp));
for (const t of [/3 parts differ/, /1 line only moved/, /Named only in the newer copy/, /more wallets and websites than are compared/, /Only the first 2 parts/, /Line 2 to about 4/]) assert.match(html, t);
assert.match(safe(ctx.caseNoticesUi.compareHtml({...cmp, status: 'unchanged', change_count: 0, changes: [], moved_lines: 0, warning: null, named: {new: [], gone: [], complete: true}})), /The two texts are the same/);

// knowledge graph
const l = {from: 'subject', to: 'n1', relation: evil, source: evil, source_url: bad, date: null, date_means: null, confidence: null, basis: null, expires: null, state: 'current', facts: {}};
const g = {subject: {id: 'subject', kind: 'wallet', name: evil}, nodes: [{id: 'subject', kind: 'wallet', name: evil, network: evil}, {id: 'n1', kind: 'organisation', name: evil}, {id: 'n2', kind: 'incident', name: evil}, {id: 'n3', kind: 'website', name: 'w.example'}],
  links: [l, {...l, to: 'n2', state: 'expired', expires: '2020', facts: {label: evil, programmes: [], removed_in: null}}, {...l, from: 'n2', to: 'n3', state: 'removed', date: '2026', date_means: 'list version'}], links_left_out: 2, conflicts: [{text: evil}], expired: 2, note: evil};
html = safe(ctx.knowledgeGraphUi.graphHtml(g));
for (const t of [/3 links/, /2 of them expired or removed/, /Does not fit together/, /date not recorded/, /not recorded/, /expired, counts for nothing/, /removed from the list/, /2 more links/, /<svg/, /stroke-dasharray/]) assert.match(html, t);
assert.equal((html.match(/data-kg-ref/g) || []).length, 2);
assert.match(safe(ctx.knowledgeGraphUi.graphHtml({...g, links: [], conflicts: [], expired: 0, links_left_out: 0})), /These records hold no link/);

// automatic steps: a step that failed is never shown as "nothing found"
const res = {step: 1, check: 'labels', state: 'failed', tries: 3, by: evil, at: 't', found: [], gaps: [evil], limits: [], checked: 0};
const auto = {items: [{case_playbook_id: evil, title: evil, version: 1, runs: 2, steps: [{step: 1, text: evil, does: evil}, {step: 2, text: 'b', does: 'c'}, {step: 3, text: 'd', does: 'e'}], latest: {id: 'r', started_by: evil, started_at: 't', remaining: [3], finished: false, results: [res, {...res, step: 2, state: 'checked', tries: 1, gaps: [], limits: [evil], checked: 4}]}}], note: evil};
html = safe(ctx.playbookAutoUi.autoHtml(auto, true));
assert.match(html, /not checked/); assert.equal((html.match(/Nothing found in/g) || []).length, 1); assert.match(html, /Nothing found in 4 records/); assert.match(html, /1 step left/); assert.match(html, /Go on/); assert.match(html, /\|open\|/);
assert.doesNotMatch(ctx.playbookAutoUi.autoHtml(auto, false), /data-auto-run/);
const python = fs.readFileSync(path.join(__dirname, '../../backend/app/playbook_runner.py'), 'utf8');
for (const [k, v] of Object.entries(ctx.playbookAutoUi.CHECKS)) assert.ok(python.includes(`"${k}": ("${v}"`), k);
assert.equal((python.match(/^CHECKS = [\s\S]*?\)\}$/m)[0].match(/": \("/g) || []).length, Object.keys(ctx.playbookAutoUi.CHECKS).length);

// reports
const t = {received: 5, checked: 3, accepted: 1, refused: 2, waiting: 2, corrections_received: 1, corrections_accepted: 0};
assert.match(ctx.reportTotalsText(t), /5 received, 3 checked by a person \(1 accepted, 2 refused\), 2 waiting/);
assert.equal(ctx.reportTotalsText({...t, received: evil}), ''); assert.equal(ctx.reportTotalsText({}), '');
const m = {id: evil, created_at: 't', wish_text: evil, explanation: evil, contact: evil, report_ref: evil, report: {id: evil, status: 'accepted', scam_type: evil, network: evil, address: evil, label_id: 'x'}, status: 'new'};
html = safe(ctx.reportCorrectionsUi.listHtml({items: [m, {...m, report: null}, {...m, status: 'accepted', reviewed_by: evil, review_note: evil}], note: evil}));
assert.equal((html.match(/name="refuse"/g) || []).length, 1); assert.match(html, /No report has the reference/); assert.match(html, /A label was made/);

const index = read('index.html'), page = read('report.html');
for (const f of ['casenotices.js', 'knowledgegraph.js', 'playbookauto.js', 'reportcorrections.js']) assert.equal(index.split(`src="${f}"`).length, 2, f);
assert.ok(index.indexOf('src="caseplaybooks.js"') < index.indexOf('src="playbookauto.js"') && index.indexOf('src="directory.js"') < index.indexOf('src="knowledgegraph.js"'));
for (const id of ['fixRef', 'fixWish', 'fixText', 'fixContact', 'fixConsent', 'fixWebsite', 'fixMsg', 'reportTotals', 'rCredit', 'rCreditOk']) assert.ok(page.includes(`id="${id}"`), id);
