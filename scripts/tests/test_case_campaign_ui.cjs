'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/casecampaign.js'), 'utf8') + ';globalThis.caseCampaignHtml',
  {document: {addEventListener() {}}, escapeHtml: esc, netName: n => esc(n), addrLink: (n, a) => esc(a), txLink: (n, a) => esc(a), table: (h, r) => r.flat().join(' | ')});
const bad = '<img src=x>', base = {case_id: 'A', cases_compared: 1, partial: false, services: [], note: bad, shared: [], shared_count: 0, losses: []};
test('nothing found says what was compared', () => {
  const out = html({...base, partial: true, cases: [{id: 'A', title: 'a', steps: 0}], case_count: 1});
  assert.match(out, /among 1 case that you can open/); assert.match(out, /Only your 1 most recently/); assert.doesNotMatch(out, /<img/);
});
test('connections, limits and hostile text', () => {
  const out = html({...base, cases_compared: 9, case_count: 60, shared_count: 3, cases: [{id: 'A', title: 'a', steps: 0}, {id: bad, title: bad, status: bad, steps: 2}],
    shared: [{kind: 'website', network: null, value: bad, service: null, cases: [{id: bad, recorded_as: [bad]}]}], losses: [{asset: bad, confirmed: '1', estimated: '0', entries: 2, without_amount: 1, cases: 2}]});
  assert.doesNotMatch(out, /<img/); assert.match(out, /through 1 other case\b/); assert.match(out, /Not all connected cases/); assert.match(out, /2 more are not shown/); assert.match(out, /1 without an amount/);
});
test('official filings and phishing list: links only to https, hostile text escaped, empty results said', () => {
  const records = {checked: {wallets: 2, websites: 1}, filing_count: 3, phishing_site_count: 1, note: bad,
    phishing_list: {name: bad, date: '2026-01-01', licence: 'Apache-2.0', url: 'https://example.test/list'},
    filings: [{title: bad, authority: 'TEST court', date: '2026-01-02', url: 'javascript:alert(1)', stage: bad, wallets_in_filing: 4,
      wallets: [{network: 'bitcoin', address: bad, where: bad, label: '', cases: [{id: 'A', recorded_as: ['linked wallet']}]}]},
      {title: 'TEST filing', authority: 'TEST', date: null, url: 'https://example.test/f.pdf', stage: '', wallets_in_filing: 1, wallets: [{network: 'bitcoin', address: 'x', where: '', label: '', cases: []}]}],
    phishing_sites: [{host: bad, matched: bad, cases: [{id: bad, recorded_as: [bad]}]}]};
  const out = html({...base, cases: [{id: 'A', title: 'Case A', steps: 0}], case_count: 1, public_records: records});
  assert.doesNotMatch(out, /<img/); assert.doesNotMatch(out, /href="javascript/); assert.match(out, /href="https:\/\/example\.test\/f\.pdf"/);
  assert.match(out, /names 4 wallets in AMLPro's list/); assert.match(out, /1 more filings are not shown/); assert.match(out, /Case A <span class="hint">\(linked wallet\)/);
  assert.match(out, /2 wallets and 1 website of these cases were compared/); assert.match(out, /not stated/);
  const none = html({...base, cases: [{id: 'A', title: 'a', steps: 0}], case_count: 1, public_records: {...records, filings: [], filing_count: 0, phishing_sites: []}});
  assert.match(none, /No official filing in AMLPro names a wallet/); assert.match(none, /No website of these cases is on the phishing list/);
  assert.doesNotMatch(html({...base, cases: [{id: 'A', title: 'a', steps: 0}], case_count: 1}), /Official filings/);   // older answers without the field
});
