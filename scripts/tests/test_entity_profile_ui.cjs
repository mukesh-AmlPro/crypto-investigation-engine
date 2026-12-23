'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const ctx = {document: {addEventListener() {}}, window: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'), String};
vm.runInNewContext(read('entity-profile.js'), ctx);
const sec = (data, status = 'ok') => ({status, data, source: 'S', url: 'https://s.test', retrieved_at: '2026-12-23T04:00:00'});
const base = {name: 'Acme<', note: 'n', connections: [{kind: 'same_lei', confidence: 'high', text: 'same id'}],
  registry: sec({matches: [{legal_name: 'ACME <b>', lei: 'L', url: 'https://g.test'}], total: 38}), facts: sec({matches: [{name: 'A', url: 'https://w.test', website: 'javascript:alert(1)'}]}),
  complaints: sec({company: 'Acme, Inc.', total: 10007, fraud_or_scam: 412, recent: []}), crypto_complaints: {companies: [{company: 'Acme <Co>', total: 1200, last: '2026-12-01', issues: {'Fraud or scam': 300}, years: {2023: 1, 2024: 2, 2025: 3, 2026: 4}}], matched: 7, updated: '2026-12-23', licence: 'CC0', url: 'https://c.test', covers: 'x'}, sec_cases: {cases: [{number: 'LR-9', published: '2023-06-06', companies: ['Acme <Ltd>'], url: 'https://www.sec.gov/lr-9'}], matched: 12, updated: '2026-12-22', since: '1995', releases: 4858, url: 'https://www.sec.gov/r'}, filings: sec({company: null, company_known: false, releases: {checked: 25, matches: [{number: 'LR-1<', published: '2026-12-01', url: 'https://www.sec.gov/x'}]}, releases_url: 'https://www.sec.gov/r'}), news: sec(null, 'unavailable'),
  amlpro: {wallets: [{network: 'tron', category: 'scam', wallets: 3, classification: 'c', source: 's'}], sanctions: [], phishing_domains: {count: 1200, examples: ['bad.test'], note: 'x', list_date: 'd'}}};

test('profile shows sourced sections, limits and escaped text', () => {
  const html = ctx.entityProfileUx.profileHtml(base);
  assert.match(html, /<h2>Acme&lt;<\/h2>/);
  assert.match(html, /ACME &lt;b>/);
  assert.match(html, /10,007<\/b> complaints about Acme, Inc\., <b>412<\/b>/);
  assert.match(html, /38 companies in the register match/);
  assert.match(html, /1,200 reported phishing domains/);
  assert.match(html, /Counts only/);
  assert.doesNotMatch(html, /href="javascript/);
});

test('a source that did not answer is not shown as an empty result', () => {
  const html = ctx.entityProfileUx.profileHtml(base);
  assert.match(html, /did not answer.*does not mean there is nothing to find/);
  assert.doesNotMatch(html, /No crime-related news links/);
});

test('licence view lists the policy, shipped lists and the register', () => {
  vm.runInNewContext(read('central.js'), ctx);
  const html = ctx.centralUx.licenceHtml({licence_policy: [{class: 'A', name: 'Preferred', rule: 'r'}], bundled: [{dataset: 'List', class: 'A', licence: 'MIT', records: 443, unique: 443, version: 'v', changes: 'c', url: 'https://x.test'}],
    register: {reviewed: 'd', note: 'n', states: {blocked: 'Do not collect'}, sources: [{name: 'T', gives: 'g', class: 'C', state: 'blocked', terms: 't', url: ''}]}});
  assert.match(html, /Preferred/); assert.match(html, /443/); assert.match(html, /Do not collect/);
  assert.match(ctx.centralUx.licenceHtml({}), /Licence policy/);
});

test('saved evidence states what each source said, including the ones that did not answer', () => {
  const b = ctx.entityProfileUx.evidenceBody({...base, name: 'Acme', retrieved_at: '2026-12-23T04:00:00+00:00'});
  assert.equal(b.evidence_type, 'company_profile');
  assert.match(b.description, /10007 total, 412 filed as fraud or scam/);
  assert.match(b.description, /News links: This source did not answer/);
  assert.match(b.description, /1200 reported phishing domains/);
  assert.ok(b.description.length <= 5000 && b.limitations);
});

test('SEC section separates a missing company, a failed list and releases that only mention the name', () => {
  const show = d => ctx.entityProfileUx.profileHtml({...base, filings: sec({releases_url: 'https://www.sec.gov/r', ...d})});
  const html = ctx.entityProfileUx.profileHtml(base);
  assert.match(html, /LR-1&lt;/); assert.match(html, /defendant, a victim or only mentioned/); assert.match(html, /No SEC number is recorded/);
  assert.match(show({company: null, company_failed: true, releases: null}), /filings did not load[\s\S]*release list did not load/);
  const full = show({company: {name: 'ACME <i>', url: 'https://www.sec.gov/c', tickers: ['ACM'], former_names: ['Old'], filings: [{form: '10-K', filed: '2026-02-01', url: 'https://www.sec.gov/f'}]}, releases: {checked: 25, matches: []}});
  assert.match(full, /ACME &lt;i>/); assert.match(full, /10-K/); assert.match(full, /None of the 25 most recent releases/);
  assert.match(ctx.entityProfileUx.evidenceBody({...base, retrieved_at: 'x'}).description, /US SEC: no SEC company recorded; LR-1</);
});

test('stored crypto complaints appear even when the live source is down', () => {
  const html = ctx.entityProfileUx.profileHtml({...base, complaints: sec(null, 'unavailable')});
  assert.match(html, /Acme &lt;Co>/); assert.match(html, /1,200/); assert.match(html, /2024: 2 · 2025: 3 · 2026: 4/); assert.doesNotMatch(html, /2023: 1/);
  assert.match(html, /7 companies match/);
  assert.match(ctx.entityProfileUx.evidenceBody({...base, retrieved_at: 'x'}).description, /stored, 2026-12-23\): Acme <Co>: 1200, 300 filed as fraud/);
  assert.match(ctx.entityProfileUx.profileHtml({...base, crypto_complaints: {...base.crypto_complaints, companies: [], matched: 0}}), /may use its legal name/);
});

test('stored SEC cases say what a match does and does not mean', () => {
  const html = ctx.entityProfileUx.profileHtml(base);
  assert.match(html, /LR-9/); assert.match(html, /Acme &lt;Ltd>/); assert.match(html, /12 releases match; the newest 1/); assert.match(html, /settled, dismissed or won by the company/);
  assert.match(ctx.entityProfileUx.profileHtml({...base, sec_cases: {...base.sec_cases, cases: [], matched: 0}}), /name only people/);
  assert.match(ctx.entityProfileUx.evidenceBody({...base, retrieved_at: 'x'}).description, /LR-9 2023-06-06/);
});

test('news follows the profile and a failed answer is not shown as no news', async () => {
  const waiting = {...base, news: sec(null, 'loading')};
  assert.match(ctx.entityProfileUx.profileHtml(waiting), /id="epNews"[\s\S]*Not loaded yet/);
  assert.match(ctx.entityProfileUx.evidenceBody({...waiting, retrieved_at: 'x'}).description, /News links: Not loaded yet/);
  ctx.api = async url => { assert.match(url, /entity-profile\/news\?q=Acme/); return sec({articles: []}); };
  await ctx.entityProfileUx.loadNews(waiting);
  assert.equal(waiting.news.status, 'ok');
  ctx.api = async () => { throw new Error('x'); };
  await ctx.entityProfileUx.loadNews(waiting);
  assert.equal(waiting.news.status, 'unavailable');
});
