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
  complaints: sec({company: 'Acme, Inc.', total: 10007, fraud_or_scam: 412, recent: []}), news: sec(null, 'unavailable'),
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
