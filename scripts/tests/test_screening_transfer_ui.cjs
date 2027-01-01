'use strict';
// S7.21.03 / S7.21.04: deposit and withdrawal screening UI. All data is TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const escapeHtml = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function load() {
  const ctx = {escapeHtml, fmtTime: v => `T(${v})`};
  vm.runInNewContext(read('screening-transfer.js'), ctx);
  return ctx.screeningTransfer;
}

const deposit = {
  direction: 'deposit', network: 'bitcoin', address: 'tb1-deposit', tx_hash: 'fixture-hash',
  received: [{asset: 'BTC', amount: '0.75', contract: null}], senders_found: 7, senders_truncated: true,
  results: [{address: '<img src=x>', status: 'Verified Illicit Attribution', reasons: ['Labelled <scam>'], data_gaps: []}],
  overall: {status: 'Verified Illicit Attribution', reasons: ['1 of 5'], review_required: true,
    review_reasons: ["The result is 'Verified Illicit Attribution'."], action: 'Review before crediting this deposit.',
    policy_version: 3, policy_jurisdiction: 'in'},
  scope: 'Earlier hops of the funds were not traced.', note: 'A lead to review, not proof.', saved: {status: 'saved', id: 'x'}
};

test('deposit result shows the server decision, senders, cap and scope, escaped', () => {
  const html = load().resultHtml(deposit);
  assert.match(html, /Deposit result:/);
  assert.match(html, /Review required/);
  assert.match(html, /Review before crediting this deposit/);
  assert.match(html, /0\.75 BTC/);
  assert.match(html, /Sender limit reached/);
  assert.match(html, /Review policy version 3 \(in\)/);
  assert.match(html, /not traced/);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&lt;scam&gt;/);
});

test('withdrawal without review says it is not clearance and unknown statuses never look clean', () => {
  const ux = load();
  const html = ux.resultHtml({direction: 'withdrawal', network: 'bitcoin', address: 'tb1-dest', results: [
    {address: 'tb1-dest', status: 'No Direct Match Found', reasons: ['None of the checks found a match.'], data_gaps: []}],
  overall: {status: 'No Direct Match Found', reasons: [], review_required: false, review_reasons: [],
    action: 'No review required by these checks or your policy. This is not clearance.'}, scope: 's', note: 'n',
  saved: {status: 'unavailable', warning: 'This withdrawal screening could not be saved.'}});
  assert.match(html, /Withdrawal result:/);
  assert.match(html, /No review required/);
  assert.match(html, /not clearance/);
  assert.match(html, /could not be saved/);
  assert.doesNotMatch(html, /Sender limit/);
  const odd = ux.resultHtml({direction: 'withdrawal', results: [], overall: {status: 'new-status'}, scope: '', note: ''});
  assert.match(odd, /Unrecognized result: new-status/);
  assert.match(odd, /Review required/);  // a missing decision is never shown as "no review"
});

test('payload sends only the fields of the chosen direction', () => {
  const ux = load();
  assert.deepEqual(JSON.parse(JSON.stringify(ux.payload('deposit', 'bitcoin', 'h', 'a'))),
    {network: 'bitcoin', tx_hash: 'h', deposit_address: 'a'});
  assert.deepEqual(JSON.parse(JSON.stringify(ux.payload('withdrawal', 'bitcoin', 'h', 'a'))), {network: 'bitcoin', address: 'a'});
});

test('history lists saved screenings and handles empty or failed loads', () => {
  const ux = load();
  assert.match(ux.historyHtml(null), /could not be loaded/);
  assert.match(ux.historyHtml({items: []}), /No saved deposit or withdrawal/);
  const html = ux.historyHtml({truncated: true, items: [{screened_at: 'now', direction: 'deposit', network: 'bitcoin',
    address: 'tb1-<b>', status: 'Insufficient Data', review_required: true}]});
  assert.match(html, /T\(now\) · deposit · bitcoin · tb1-&lt;b&gt;/);
  assert.match(html, /Review required/);
  assert.match(html, /most recent/);
});

test('the Screening page has the card and loads the script after the queue', () => {
  const html = read('index.html');
  for (const id of ['stForm', 'stDir', 'stNet', 'stTx', 'stAddr', 'stGo', 'stResult', 'stHistory']) assert.match(html, new RegExp(`id="${id}"`));
  assert.ok(html.indexOf('screening-transfer.js') > html.indexOf('screening-queue.js'));
});

test('transfer history distinguishes unavailable and legacy evidence and escapes sources', () => {
  const html = load().historyHtml({items: [{direction: 'deposit', status: 'Insufficient Data',
    screened: [{address: 'a', ofac_snapshot_id: 'v<1>', match_sources: ['UK <fixture>']},
      {address: 'b', ofac_snapshot_id: null}, {address: 'legacy'}]}]});
  assert.match(html, /a · OFAC snapshot: v&lt;1&gt; · UK &lt;fixture&gt;/);
  assert.match(html, /b · OFAC snapshot: unavailable/);
  assert.match(html, /legacy · OFAC snapshot: not recorded per address/);
  assert.doesNotMatch(html, /<fixture>/);
});

test('S7.23 Travel Rule reference is shown escaped, links only https sources and states no unverified threshold', () => {
  const ux = load();
  const ref = {jurisdiction: 'us', name: 'US <rule>', rule: 'Transmittals of $3,000 or more', reviewed: '2027-01-01',
    threshold: {amount: 3000, currency: 'USD', verified: true}, self_hosted: null, status_notes: ['Proposal <withdrawn>'],
    sources: [{title: 'FinCEN', url: 'https://www.fincen.gov/x', checked: '2027-01-01'},
      {title: 'Bad', url: 'javascript:alert(1)', checked: null}],
    note: 'AMLPro does not collect, verify, store or transmit Travel Rule information.'};
  const html = ux.resultHtml({...deposit, travel_rule: ref});
  assert.match(html, /Travel Rule reference: US &lt;rule&gt;/);
  assert.match(html, /Amount threshold: 3,000 USD\./);
  assert.match(html, /Proposal &lt;withdrawn&gt;/);
  assert.match(html, /href="https:\/\/www\.fincen\.gov\/x" target="_blank" rel="noopener noreferrer"/);
  assert.doesNotMatch(html, /href="javascript/);
  assert.match(html, /Bad \(not read by AMLPro\)/);
  assert.match(html, /does not collect, verify, store or transmit/);
  const unverified = ux.travelRuleHtml({...ref, threshold: {amount: 1000, currency: 'EUR', verified: false}, self_hosted: 'Over EUR 1,000'});
  assert.match(unverified, /No amount threshold is stated here/);
  assert.match(unverified, /Self-hosted addresses: Over EUR 1,000/);
  assert.equal(ux.travelRuleHtml(null), '');
  assert.doesNotMatch(ux.resultHtml(deposit), /Travel Rule/);  // generic policy: nothing shown
});
