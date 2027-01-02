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
  assert.match(html, /without an approved shared label<\/td><td>3</);
  assert.match(html, /without a verified label<\/td><td>3</);
  assert.match(html, /without a recorded reference<\/td><td>6</);
  data.by_network.bitcoin = 7;
  data.label_audit.referenced_verified_addresses = 6;
  const combined = await scope.centralUx.RENDER.coverage();
  assert.match(combined, /without an approved shared label<\/td><td>10</);
  assert.match(combined, /without a recorded reference<\/td><td>0</);
  data.label_audit.referenced_verified_addresses = 7;
  data.by_network = {};
  const incomplete = await scope.centralUx.RENDER.coverage();
  assert.match(incomplete, /without an approved shared label<\/td><td>—</);
  assert.match(incomplete, /without a recorded reference<\/td><td>—</);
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
