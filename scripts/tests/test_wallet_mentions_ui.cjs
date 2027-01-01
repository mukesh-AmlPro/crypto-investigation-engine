// S10.8.02. The interface can cite one original source without turning repeats into evidence.
'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
require('../../frontend/wallet-mentions.js');
const {summary, resultHtml, listHtml, citation, sourceLink} = globalThis.walletMentionsUx;
const first = {network: 'ethereum', address: '0x' + '1'.repeat(40), match: 'exact', title: 'TEST FIXTURE notice',
  source_id: 'fixture', source_class: 'Official advisory', published_on: '2025-02-26', checked_on: '2026-12-31',
  url: 'https://example.test/notice', urls: ['https://example.test/notice'], scope: 'Reported role only',
  copies: 10, sha256: 'e'.repeat(64), label: 'Reported address', review: 'Reviewed', reference: 'test-fixture',
  version: '1', locator: 'Row 4', licence: 'MIT', reliability: 'Limited'};
const other = {...first, title: 'Other claim', match: 'ambiguous', network: null, published_on: null, source_class: 'Community dataset'};
const response = {network: 'ethereum', address: first.address, exact_origins: 1, status: 'partial', items: [first, other],
  coverage: {sources: 2, searched: ['one','two'], unavailable: ['three'], disabled: ['four']},
  retrieved_at: '2027-01-01T02:33:44Z', note: 'No match does not mean a wallet is safe.'};

test('source, date, review and original document stay with each claim', () => {
  const html = resultHtml(response);
  for (const s of ['2025-02-26', '2026-12-31', response.retrieved_at, 'Row 4', 'MIT', first.sha256, first.url,
    'Limited', 'Reported role only', 'Publication date unknown', 'Ambiguous', 'Grouped 10 records from one origin.',
    'three', 'four', 'noopener noreferrer', 'Coverage and retrieval time', 'Add to case']) assert.ok(html.includes(s), s);
  assert.match(summary(response), /Exact match in 1 original source.+partial/);
  assert.equal((html.match(/data-wm-cite/g) || []).length, 2);
});

test('filtering keeps original indices and separates unknown dates and networks', () => {
  const html = listHtml(response.items, 'Community dataset', 'Unknown', 'ambiguous');
  assert.match(html, /data-wm-row="1"/);
  assert.doesNotMatch(html, /data-wm-row="0"/);
  assert.match(listHtml(response.items, 'Official advisory', '2025', 'exact'), /Showing 1 of 2/);
  assert.match(listHtml(response.items, '', 'Unknown', 'exact'), /No records match these filters/);
  assert.deepEqual(citation({...other, label: 'overridden claim'}), {
    evidence_type: 'osint wallet mention', label: 'Wallet mention', reference: 'test-fixture'});
});

test('missing, ambiguous and unavailable results cannot imply a safe wallet', () => {
  const miss = {...response, items: [], exact_origins: 0};
  assert.match(summary(miss), /No match in the sources searched/);
  assert.match(summary({...miss, items: [other]}), /Only ambiguous/);
  assert.match(summary({...miss, status: 'unavailable'}), /No sources were available/);
  assert.doesNotMatch(resultHtml(miss), /Add to case/);
  assert.ok(resultHtml(miss).includes(response.note));
});

test('untrusted text stays inert, and source links are HTTPS and free of credentials', () => {
  const hostile = '"><svg onload="bad()">';
  const bad = {...first, address: hostile, label: hostile, review: hostile, locator: hostile,
    source_class: hostile, published_on: hostile, title: hostile, urls: ['javascript:bad()']};
  assert.doesNotMatch(resultHtml({...response, items: [bad], note: hostile}), /<svg|javascript:/);
  for (const url of ['data:,oops','http://example.test/', 'https://me@example.test/', 'https://example.test/?key=bad',
    'https://example.test/#unsafe', 'not a URL']) assert.equal(sourceLink(url, 'bad'), '');
});

test('document matches remain separate from source-stated networks and expose partial coverage', () => {
  const {documentHtml} = globalThis.walletMentionsUx;
  const d = {address: first.address, sha256: first.sha256, match: 'ambiguous', limits: ['Reached limit'],
    note: 'Review source', coverage: 'Visible text only', locations: ['line 2', '<img src=x>'], occurrences: 2};
  const html = documentHtml(d);
  assert.match(html, /network unconfirmed/);
  assert.match(html, /line 2/);
  assert.match(html, /Reached limit/);
  assert.match(html, /data-wm-cite/);
  assert.doesNotMatch(html, /<img|Exact network/);
  const miss = documentHtml({...d, match: 'none'});
  assert.match(miss, /No match in the portion read/);
  assert.doesNotMatch(miss, /data-wm-cite/);
});
