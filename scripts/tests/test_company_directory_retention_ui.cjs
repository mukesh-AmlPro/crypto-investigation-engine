// S10.6, S10.6.03, S7.22.02, S7.22.05, S1.14, S12.17.03/04. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = createContext({escapeHtml, fmtTime: v => v, fmtBytes: n => n + ' B', table: (h, r) => `<table>${h.join()}${r.flat().join('|')}</table>`, document: {addEventListener() {}, getElementById: () => null}});
for (const f of ['companyrecords.js', 'directory.js', 'retention-admin.js', 'entity-profile.js']) runInContext(read(f), ctx);
const evil = '<img src=x onerror=alert(1)>', bad = 'javascript:alert(1)';
const safe = h => { assert.doesNotMatch(h, /<img|href="javascript/); assert.doesNotMatch(h, /undefined|NaN|\[object/); return h; };

// company records
const r = {id: 'x"' + evil, summary: evil, source: evil, source_url: bad, published_on: null, observed_on: '2025-01-02', author: evil, says: 'says_no', kind: 'policy', correction_reason: evil};
const d = {stages: {allegation: 'Allegation: a', charge: 'Charge or lawsuit: b', settlement: 'Settlement: c', conviction: 'Conviction: d', cleared: 'Dismissed: e'}, topics: {kyc: 'Identity', travel_rule: 'Travel rule'}, says: {says_yes: 'Yes', says_no: 'Says no'}, note: evil,
  companies: [{company: evil, legal: {allegation: [], charge: [{...r, kind: 'legal'}], settlement: [], conviction: [], cleared: []}, policy: {kyc: [r], travel_rule: []}, corrected: [r]}]};
let html = safe(ctx.companyRecordsUi.listHtml(d, true));
assert.match(html, /Charge or lawsuit: b/); assert.doesNotMatch(html, /Conviction: d/); assert.match(html, /nothing recorded/); assert.match(html, /page without a date/); assert.match(html, /data-company-correct/);
assert.doesNotMatch(ctx.companyRecordsUi.listHtml(d, false), /data-company-correct/);
const empty = {...d, companies: [{...d.companies[0], legal: {allegation: [], charge: [], settlement: [], conviction: [], cleared: []}, corrected: []}]};
assert.match(ctx.companyRecordsUi.listHtml(empty, true), /does not mean that there is nothing/);
const form = safe(ctx.companyRecordsUi.formHtml(d)), v = {ccrCompany: ' A ', ccrStage: 'charge', ccrTopic: 'kyc', ccrSays: 'says_yes', ccrSource: 's', ccrUrl: 'u', ccrDated: '', ccrRead: 'd', ccrText: 't', ccrWhy: 'because'};
for (const id of Object.keys(v)) assert.ok(form.includes(`id="${id}"`), id);
let b = ctx.companyRecordsUi.body(x => ({...v, ccrKind: 'legal'})[x], null);
assert.ok(b.stage === 'charge' && !('topic' in b) && !('correction_of' in b) && b.published_on === null && b.company === 'A');
b = ctx.companyRecordsUi.body(x => ({...v, ccrKind: 'policy'})[x], 'old');
assert.ok(!('stage' in b) && b.topic === 'kyc' && b.correction_of === 'old' && b.correction_reason === 'because');

// directory and references
const item = {name: evil, kind_name: evil, wallet_count: 1, networks: [evil], legal: null, sources: [{url: bad, name: evil, date: 'd', date_means: evil, licence: null}], court_release_count: null, court_releases: [], complaint_count: null, licence_status: 'not known', licence_note: evil};
const linked = {...item, legal: {names: [evil], relation: evil}, court_release_count: 0, complaint_count: 2, complaints_url: bad, complaints_updated: 'u'};
html = safe(ctx.directoryUi.directoryHtml({items: [item, linked], matched: 5, total: 9, note: evil}));
for (const t of [/not looked up/, /no stored SEC release/, /not known/, /unverified/, /5 of 9/]) assert.match(html, t);
assert.match(ctx.directoryUi.directoryHtml({items: [{...item, sources: Array(5).fill(item.sources[0])}], matched: 1, total: 9, note: ''}), /3 more sources/);
assert.match(safe(ctx.directoryUi.directoryHtml({items: [], matched: 0, total: 9, note: ''})), /says nothing about the name/);
const list = {url: bad, licence: evil, releases: 3, since: '1995', updated: 'u'};
html = safe(ctx.directoryUi.referencesHtml({items: [{date: null, title: evil, url: bad, authority: evil, stage: evil, wallet_count: 1, networks: [evil], checked: 'c'}], sec: null, sec_list: list, note: evil}));
assert.match(html, /date not recorded/); assert.match(html, /Enter a company name/);
html = safe(ctx.directoryUi.referencesHtml({items: [], sec: {cases: [{published: 'p', url: bad, number: evil, companies: [evil], stage: evil}], matched: 4, warning: evil}, sec_list: list, note: evil}));
assert.match(html, /4 fit; the newest 1/);

// profile: news by stage, a stage that is unknown to the page is unclear
const names = {conviction: 'CONVICTION', charge: 'CHARGE', unclear: 'UNCLEAR'}, art = (title, stage) => ({title, url: bad, site: evil, seen: 's', language: 'English', stage});
const sec = data => ({data, status: 'ok', url: bad, source: evil, retrieved_at: ''}), none = sec({matches: []});
html = safe(ctx.entityProfileUx.profileHtml({name: evil, stages: names, stage_rule: 'RULE', connections: [], amlpro: {sanctions: [], wallets: [], phishing_domains: {count: 0}}, registry: none, facts: none, complaints: sec({company: null}),
  filings: sec({company: null, releases: {checked: 1, matches: [{number: 'LR-1', url: bad, published: 'p', stage: 'charge'}]}, releases_url: bad}), sec_cases: {cases: [], releases: 1, url: bad}, crypto_complaints: {companies: [], url: bad}, news: sec({articles: [art('T-1', 'charge'), art('T-2', 'conviction'), art(evil, 'odd'), art('T-3')]}), note: ''}));
const order = html.slice(html.indexOf('epNews'));
assert.ok(order.indexOf('CONVICTION') < order.indexOf('T-2') && order.indexOf('T-2') < order.indexOf('CHARGE') && order.indexOf('CHARGE') < order.indexOf('T-1') && order.indexOf('T-1') < order.indexOf('UNCLEAR') && order.indexOf('UNCLEAR') < order.indexOf('T-3'));
assert.match(order, /RULE/);

// retention: only a file whose retention is over can be deleted here
const file = {id: evil, case_id: evil, case_title: evil, case_status: 'in_progress', original_filename: evil, size_bytes: 5, sha256: 'h', uploaded_by: evil, uploaded_at: 'u', retention_until: 'r', file_hold: false, case_hold: false, deleted_at: null};
const list2 = (state, more) => safe(ctx.retentionUi.retentionHtml({state, states: {due: 'Over', hold: 'Hold', retained: 'Kept', deleted: 'Gone'}, counts: {due: 1, hold: 1, retained: 1, deleted: 1}, items: [{...file, ...more}], offset: 0, limit: 50, retention_days: 9, note: evil}));
assert.match(list2('due', {}), /data-retention-delete/);
for (const [state, more, text] of [['hold', {file_hold: true}, /hold on the file/], ['hold', {case_hold: true}, /hold on the case/], ['retained', {}, /Kept until r/], ['deleted', {deleted_at: 'x', deleted_by: evil}, /The record stays/], ['due', {case_hold: true}, /hold on the case/]]) {
  html = list2(state, more); assert.match(html, text); assert.doesNotMatch(html, /data-retention-delete/);
}
assert.match(ctx.retentionUi.question(file), /cannot be restored/);

const index = read('index.html'), products = read('products.js');
for (const f of ['companyrecords.js', 'directory.js', 'retention-admin.js']) assert.equal(index.split(`src="${f}"`).length, 2, f);
for (const id of ['scForm', 'scTxHash', 'stForm', 'sqCard', 'rrList', 'wpForm', 'epCard', 'erCard']) assert.ok(index.includes(`id="${id}"`), id);
assert.match(products, /part: \['kyt'/); assert.match(products, /part: \['entities'/);
