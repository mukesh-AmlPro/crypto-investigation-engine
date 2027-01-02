'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'),
  api: async () => ({network: 'ethereum', address: '0x<a>', note: 'n', official_sanctions: [],
    attributed_labels: [{label: 'L', category: 'exchange', classification: 'INDEPENDENTLY VERIFIED', confidence: 'high', source: 'S', exportable: false}],
    unverified_intelligence: [{categories: ['sanctioned'], entity: null, dataset: 'MBAL', sanctions_note: 'x'}], research_observations: [],
    same_address_on_other_evm_networks: {}})};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/central.js'), 'utf8'), ctx);

test('master search keeps layers apart and marks non-exportable and non-official items', async () => {
  const html = await ctx.centralUx.RENDER.search('ethereum', '0xabc');
  assert.match(html, /0x&lt;a>/);
  assert.match(html, /Official sanctions matches<\/b> \(0\)/);
  assert.match(html, /not exportable/);
  assert.match(html, /not an official sanctions match/);
});

test('coverage keeps shared records apart from verified pairs, overlap and missing recounts', async () => {
  const data = {snapshot_at: '2026-12-31', supported_networks: 37, by_network: {ethereum: 12},
    layers_by_network: {ethereum: {labels: 9, unverified: 7}}, label_audit: {shared_label_records: 15,
    labelled_addresses: 9, verified_label_addresses: 6, referenced_verified_addresses: 0, multi_layer_addresses: 4}};
  const scope = {document: {addEventListener() {}}, api: async () => data};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/central.js'), 'utf8'), scope);
  const html = await scope.centralUx.RENDER.coverage();
  assert.match(html, /Approved shared label records[^<]*<\/td><td>15/);
  assert.match(html, /source and reference<\/td><td>0/);
  assert.match(html, /more than one layer<\/td><td>4/);
  assert.match(html, /figures overlap/);
  delete data.label_audit;
  const old = await scope.centralUx.RENDER.coverage();
  assert.match(old, /Recount now/);
  assert.doesNotMatch(old, /Verified pairs/);
});

function lookupFixture(api) {
  const events = {};
  const listen = (name, fn) => { events[name] = fn; };
  const select = {replaceChildren() {}, add(option) { this.value = option.value; }};
  const input = {value: ''};
  const p = {};
  const form = {addEventListener: listen, reset() { input.value = ''; }};
  const chip = {querySelector: tag => ({select, input, p, form})[tag]};
  const scope = {
    api, signedInUser: {role: 'investigator'}, NETS: [{id: 'ethereum'}],
    Option: function (label, value) { this.value = value; },
    MutationObserver: class { constructor(fn) { events.session = fn; } observe() {} },
    window: {addEventListener: listen},
    document: {
      addEventListener(name, fn) { if (name === 'DOMContentLoaded') fn(); },
      querySelector(selector) { assert.equal(selector, 'header.top'); return {after(node) { assert.equal(node, chip); }}; },
      createElement: () => chip, getElementById: () => null
    }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/central.js'), 'utf8'), scope);
  input.value = ' 0xAbC ';
  return {events, input, p, scope, submit: () => events.submit({preventDefault() {}})};
}

const lead = {summary: {official_sanctions_match: false, attributed_labels: 1, unverified_labels: 2, research_observations: 3}};

test('shared investigator lookup uses one exact address and separates leads from official matches', async () => {
  const paths = [];
  const f = lookupFixture(async path => { paths.push(path); return lead; });
  await f.submit();
  assert.deepEqual(paths, ['/api/v1/intel/central/ethereum/0xAbC']);
  assert.match(f.p.textContent, /No official sanctions match.*Unverified leads 2.*does not mean safe/);
  f.scope.api = async () => ({summary: {...lead.summary, official_sanctions_match: true}});
  await f.submit();
  assert.match(f.p.textContent, /^Official sanctions match/);
});

test('errors and missing evidence never imply a negative match', async () => {
  for (const api of [async () => { throw Error('403'); }, async () => ({summary: {}})]) {
    const f = lookupFixture(api);
    await f.submit();
    assert.match(f.p.textContent, /^Lookup unavailable/);
  }
});

test('changed input, navigation and session transitions invalidate pending replies', async () => {
  for (const event of ['input', 'hashchange', 'session']) {
    const f = lookupFixture(async () => lead);
    const pending = f.submit();
    f.events[event]();
    await pending;
    assert.equal(f.p.textContent, '');
    if (event !== 'input') assert.equal(f.input.value, '');
  }
});

test('signed-out and invalid address lookups send no requests', async () => {
  let calls = 0;
  const f = lookupFixture(async () => { calls++; return lead; });
  f.input.value = '../other';
  await f.submit();
  f.input.value = '0xabc';
  f.scope.signedInUser = null;
  await f.submit();
  assert.equal(calls, 0);
});

test('a research observation is shown to the investigator in words', async () => {
  const f = lookupFixture(async () => ({...lead, research_observations: [{text: 'Study: liquidity taken out. It is not proof.'}, {dataset: 'no text'}]}));
  await f.submit();
  assert.match(f.p.textContent, /Study: liquidity taken out\. It is not proof\. · Leads are not proof/);
});

test('tiers name what each is a part of, the target honestly, and what does not fit', () => {
  const tier = (id, name, part_of, addresses) => ({id, name, part_of, addresses, meaning: `meaning of ${id}`});
  const data = {tiers: {target: {classified: 250000000, reached_percent: 44.21, usable_percent: 44.2}, note: 'Records are counted, not owners.',
    code_index: {without_use: 31}, beside: {heuristic_only: 3, conflicting: 2, official_sanctions_matches: 7}, tiers: [tier('observed', 'Observed', null, 120), tier('unknown', 'Unknown', 'observed', 20), tier('classified', 'Classified', 'observed', 100)]},
    storage: {available: true, bytes_per_address: 70.5, volume: {usable: 2e8, total: 5e8}, note: 'A larger volume costs money.', goals: [{addresses: 250000000, more_bytes: 3.5e10, fits: false, short_by: 3.48e10}]},
    index: {not_found_means: 'can be a wallet', limits: 'never an owner', files: [{network: 'ton', status: 'loading', done_bytes: 1, total_bytes: 4}, {network: 'x<b>', status: 'refused', reason: 'limit <i>'}],
      indexes: [{network: 'ethereum', addresses: 100, programs: 9, as_of: '2027-01-01', bytes_per_address: 3.71, file_bytes: 4.1e8, source: {name: 'AWS', licence: 'MIT No Attribution'}, kinds: [{kind: 'liquidity-pool', addresses: 60, meaning: 'pool'}]}]}};
  const html = ctx.centralUx.tiersHtml(data);
  assert.match(html, /44\.21%<\/b> of the target of 25,00,00,000 classified addresses/);
  assert.match(html, /<b>Unknown<\/b><\/td><td>20<\/td><td>Observed</);
  assert.match(html, /<b>Observed<\/b><\/td><td>120<\/td><td>—</);
  assert.match(html, /Labels contradict each other<\/td><td>2/);
  assert.match(html, /short by 34\.8 GB/);
  assert.match(html, /31 of the contracts are gas storage stubs or hold no code/);
  assert.match(html, /target of 25,00,00,000 addresses needs about 0\.93 GB/);
  assert.match(html, /liquidity pool<\/td><td>60/);
  assert.match(html, /ton: being loaded \(25%\)/);
  assert.match(html, /refused\. limit &lt;i>/);
  assert.doesNotMatch(html, /x<b>/);
  const old = ctx.centralUx.tiersHtml({tiers: null, recount_needed: true, storage: {available: false, reason: 'no size was measured'}, index: {indexes: [], files: []}});
  assert.match(old, /Choose Recount now/);
  assert.match(old, /No index is loaded/);
  assert.match(old, /no size was measured/);
});

test('the contract type is shown as its own layer of the search', async () => {
  const scope = {document: {addEventListener() {}}, escapeHtml: ctx.escapeHtml, api: async () => ({network: 'ethereum', address: '0x1', note: '', official_sanctions: [], attributed_labels: [], unverified_intelligence: [], research_observations: [],
    technical_classification: [{title: 'NFT contract', meaning: 'collection', runs: '0xabc', same_program: 1200, source: {name: 'AWS'}, as_of: '2027-01-01', licence: 'MIT'}]})};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/central.js'), 'utf8'), scope);
  const html = await scope.centralUx.RENDER.search('ethereum', '0x1');
  assert.match(html, /Contract type, read from the code<\/b> \(1\)/);
  assert.match(html, /<b>NFT contract<\/b>.*runs the code of.*0xabc.*1,200 addresses run exactly this program/);
});

test('the overview shows the addresses with a contract type, and what is still open', async () => {
  const state = {snapshot: {consolidated_unique_addresses: 5, unique_addresses_by_layer: {}, by_network: {}}, live: {}, recount_running: false,
    index: {addresses: 110522478, counted: true, enabled: true, files: [{network: 'ethereum', status: 'ready', done_bytes: 9, total_bytes: 9}]}};
  const box = {innerHTML: ''}, timers = [];
  const scope = {escapeHtml: s => String(s).replace(/</g, '&lt;'), document: {addEventListener() {}, getElementById: () => box}, location: {hash: '#central'}, clearTimeout() {}, setTimeout: fn => timers.push(fn), api: async url => { if (url.endsWith('/overview')) return state; throw new Error('not here'); }};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/central.js'), 'utf8'), scope);
  const page = () => scope.centralUx.RENDER.overview();
  let html = await page();
  assert.match(box.innerHTML, /<b>11,05,22,478<\/b><span>Addresses with a contract type/);
  assert.match(html, /Contract types read from the code<\/td><td>11,05,22,478/);
  assert.doesNotMatch(html, /are loaded and can be searched|being loaded/);
  assert.equal(timers.length, 0);
  state.index.counted = false; state.recount_running = true;
  html = await page();
  assert.match(html, /join the consolidated total when the running count ends/);
  assert.equal(timers.length, 1);
  state.index = {addresses: 0, counted: true, enabled: true, files: [{network: 'ethereum', status: 'loading', done_bytes: 45, total_bytes: 100}]}; state.recount_running = false;
  html = await page();
  assert.match(box.innerHTML, /<b>45% loaded<\/b>/);
  assert.match(html, /being loaded \(45%\)/);
  state.index.files[0] = {network: 'ethereum', status: 'failed', reason: 'ConnectError: <x>'};
  html = await page();
  assert.match(box.innerHTML, /<b>—<\/b><span>Addresses with a contract type/);
  assert.match(html, /is not loaded: ConnectError: &lt;x[^<]*tried again by itself/);
});
