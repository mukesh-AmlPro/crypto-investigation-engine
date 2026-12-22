'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const X = '<img src=x onerror=alert(1)>';

function report(extra = {}) {
  const leg = {from: X, to: X, transfer_count: 12, transfers: [{amount: X, asset: X, timestamp: X, tx_hash: X}]};
  const row = {address: X, exposure: X, sanctions: X, labels: [X], amounts: [{at_most: X, asset: X, at_most_pct: X}],
    paths: [{status: 'TIME_ORDER_CONTRADICTED', hops: 2, time_order_unverified: true, legs: [leg]}]};
  return {report_id: 'r1', conclusion: X, coverage: {status: X, truncated: true}, content_sha256: X, limitations: [X],
    inverse_exposure: {source_of_funds: [row], use_of_funds: [], paths_truncated: true, note: X},
    narrative: [{text: X, tx_hash: X}], signature: {status: 'signed', key_id: X},
    behaviour_similarity: {status: 'COMPARED', note: X, wallets: [{address: X, score: 88, components: {shared_counterparties: X}}]},
    block_anchors: {anchors: [{height: 1, timestamp: X, block_hash: X, time_matches_transfer: false}], failed: [], blocks_not_read: 2, note: X}, ...extra};
}

function mount(api, seed = 'wallet') {
  const el = {}, clicks = {}, saved = [];
  for (const id of ['evidenceRun', 'evidenceSave', 'evidenceStatus', 'evidenceReport', 'trNetwork', 'trSeed']) {
    el[id] = {hidden: id === 'evidenceSave', addEventListener: (_, fn) => { clicks[id] = fn; },
      classList: {add: () => { el[id].hidden = true; }, remove: () => { el[id].hidden = false; }}};
  }
  el.forensicResult = {insertAdjacentHTML() {}};
  el.trNetwork.value = 'ethereum'; el.trSeed.value = seed;
  const context = {document: {getElementById: id => el[id]}, api, download: (...a) => saved.push(a)};
  vm.runInNewContext(read('forensic-evidence.js'), context);
  return {el, clicks, saved, html: context.forensicEvidence.evidenceHtml};
}

test('all report values are escaped and limits stay visible', () => {
  const html = mount().html(report());
  assert.doesNotMatch(html, /<img/);
  for (const part of ['11 more not listed', 'do not allow this order', 'order is unverified', 'Path limit reached',
    'block time differs', '2 not read', 'trace limit reached', '88 of 100', '/verify-report']) assert.ok(html.includes(part), part);
});

test('deviation distinguishes zero, missing history and older reports', () => {
  const render = behaviour_deviation => mount().html(report({behaviour_deviation}));
  assert.doesNotMatch(render(), /Behaviour deviation/);
  assert.match(render({status: 'INSUFFICIENT_DATA', minimum_per_window: 5}), /at least 5 dated/);
  const html = render({status: 'COMPARED', score: 0, earlier: 5, later: 6, later_starts_at: X,
    components: {counterparties: 0, asset_mix: 0, direction: 0}, note: X});
  assert.match(html, /0 of 100/);
  assert.match(html, /5 earlier transfers compared with 6/);
  assert.doesNotMatch(html, /<img/);
});

test('empty evidence is stated without a claim of safety', () => {
  const html = mount().html(report({conclusion: 'c', narrative: [], signature: {note: 'Hash only'},
    inverse_exposure: {source_of_funds: [], use_of_funds: [], note: ''}, behaviour_similarity: {status: 'INSUFFICIENT_DATA', minimum_transfers: 5},
    block_anchors: {anchors: [], failed: [], blocks_not_read: 0}}));
  for (const part of ['No flagged address found in the retrieved records', 'No settled transfer', 'At least 5', 'No transaction with a block number', 'Hash only']) assert.ok(html.includes(part), part);
  assert.doesNotMatch(html, /\bis safe\b/i);
});

test('one request per run, and only a finished report can be saved', async () => {
  assert.match(read('index.html'), /src="forensic\.js" defer><\/script>\s*<script src="forensic-evidence\.js" defer/);
  const calls = [];
  const ui = mount(async (url, o) => { calls.push([url, JSON.parse(o.body)]); return report(); });
  ui.clicks.evidenceSave();
  assert.equal(ui.saved.length, 0);
  await Promise.all([ui.clicks.evidenceRun(), ui.clicks.evidenceRun()]);
  assert.deepEqual(calls, [['/api/v1/intel/forensic-report', {network: 'ethereum', seed: 'wallet'}]]);
  ui.clicks.evidenceSave();
  assert.equal(ui.saved[0][0], 'amlpro-forensic-r1.json');
});

test('a refused request shows the reason and hides the download', async () => {
  const ui = mount(async () => { throw new Error('Pro plan needed'); });
  await ui.clicks.evidenceRun();
  assert.equal(ui.el.evidenceStatus.textContent, 'Pro plan needed');
  assert.equal(ui.el.evidenceSave.hidden, true);
  assert.equal(ui.el.evidenceRun.disabled, false);
});

test('a flagged seed wallet is stated first, with its evidence', () => {
  const html = mount().html(report({conclusion: 'This wallet itself is flagged', seed_screening: {flagged: true, sanctions: X,
    labels: [{label: X, classification: X, source: X}]}}));
  assert.match(html, /message error"><b>This wallet itself is flagged/);
  assert.ok(html.indexOf('This wallet: ') < html.indexOf('Where flagged funds'));
  assert.doesNotMatch(html, /<img/);
});

test('circular flows are escaped, bounded and marked', () => {
  const leg = {transfers: [{amount: X, asset: X, timestamp: null, tx_hash: X}]};
  const loop = {hops: 3, path: [X, X, X, X], amounts: [{at_most: X, asset: X, at_most_pct: '35'}], through_service: [X], time_order_unverified: true, legs: [leg]};
  const html = mount().html(report({circular_flows: {loops: [loop], found: 4, search_truncated: true, note: X}}));
  assert.doesNotMatch(html, /<img/);
  for (const part of ['2 other wallet(s)', '35% of amount sent', 'through a labelled service', '3 more loop(s) not listed', 'More loops may exist']) assert.ok(html.includes(part), part);
  assert.match(mount().html(report({circular_flows: {loops: [], found: 0, note: ''}})), /No loop back to this wallet/);
  assert.doesNotMatch(mount().html(report()), /Circular flows/);
});

test('unlisted tokens and missing block numbers are stated', () => {
  const r = report({narrative: [{text: 't', tx_hash: 'h', unlisted_token: true}]});
  r.block_anchors.transactions_without_block = 3;
  const html = mount().html(r);
  assert.match(html, /not on the issuer list/);
  assert.match(html, /3 cited transaction\(s\) have no block number/);
  assert.doesNotMatch(mount().html(report()), /not on the issuer list|no block number from/);
});
