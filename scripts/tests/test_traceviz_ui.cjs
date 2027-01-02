'use strict';
// S12.21.01 Trace workspace views: computed only from transfers on the canvas, escaped, assets never mixed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const root = path.join(__dirname, '../../frontend');

function load(txs, nodes, seed) {
  const FC = {nodes: new Map(nodes.map(n => [n.id, n])), seed, sel: null, visible: null};
  const ctx = {window: {}, document: {addEventListener() {}, querySelector: () => null}, setInterval: () => 0, clearInterval() {}, setTimeout() {},
    $: () => null, FC, fcVisibleTx: () => txs, fcNum: v => parseFloat(v) || 0, fcAmt: n => String(n), nid: (n, a) => n + '|' + a,
    splitId: id => { const i = id.indexOf('|'); return [id.slice(0, i), id.slice(i + 1)]; },
    tFrom: t => 'eth|' + t.from_address, tTo: t => 'eth|' + t.to_address, fcTitle: n => n.alias || n.address,
    fcNodeClass: n => (n.sanctions ? 'bad' : (n.labels || []).length ? 'entity' : ''), short: s => s, netName: n => n,
    escapeHtml: s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]))};
  vm.runInNewContext(fs.readFileSync(path.join(root, 'traceviz.js'), 'utf8'), ctx);
  return ctx.window.__traceviz;
}
const nodes = [{id: 'eth|S', address: 'S'}, {id: 'eth|A', address: 'A'}, {id: 'eth|B', address: 'B', alias: '<img src=x onerror=1>'},
  {id: 'eth|C', address: 'C', sanctions: 'Confirmed'}];
const txs = [
  {from_address: 'A', to_address: 'S', amount: '5', asset: 'ETH', timestamp: '2026-01-02T10:00:00Z', source: 'etherscan'},
  {from_address: 'S', to_address: 'B', amount: '3', asset: 'ETH', timestamp: '2026-01-03T10:00:00Z', source: 'etherscan'},
  {from_address: 'S', to_address: 'C', amount: '900', asset: 'USDT', timestamp: '2026-01-04T10:00:00Z', source: 'blockscout'}];

test('sankey uses one asset at a time and links to graph nodes', () => {
  const tv = load(txs, nodes, 'eth|S');
  tv.TV.asset = 'ETH';
  const html = tv.views.sankey(txs);
  assert.match(html, /In: 5 ETH from 1 sender/); assert.match(html, /Out: 3 ETH to 1 receiver/);
  assert.doesNotMatch(html, /903/);
  assert.match(html, /data-tvfocus="eth\|A"/);
  assert.doesNotMatch(html, /<img/);
});

test('a fake token with a known symbol is never added to the real one', () => {
  const real = '0xdAC17F958D2ee523a2206206994597C13D831ec7', fake = '0x' + '9'.repeat(40);
  const list = [{...txs[2], contract: real}, {...txs[2], contract: real.toLowerCase(), amount: '100'}, {...txs[2], contract: fake, amount: '5000000'}];
  const tv = load(list, nodes, 'eth|S'), html = tv.views.sankey(list);
  assert.equal(tv.TV.asset, 'USDT (0xdac17f…1ec7)');
  assert.match(html, /Out: 1000 USDT \(0xdac17f…1ec7\) to 1 receiver/);
  assert.match(tv.views.strip(list), /1000 USDT \(0xdac17f…1ec7\) · 5000000 USDT \(0x999999…9999\)/);
});

test('strip, counterparties, timeline and evidence come from canvas transfers', () => {
  const tv = load(txs, nodes, 'eth|S');
  const strip = tv.views.strip(txs);
  assert.match(strip, /Transfers<\/small><b>3</); assert.match(strip, /2026-01-02 – 2026-01-04/); assert.match(strip, /Flagged addresses<\/small><b>1</);
  const cp = tv.views.counterparties(txs);
  assert.match(cp, /4 addresses on the canvas/); assert.match(cp, /Sanctioned/); assert.doesNotMatch(cp, /<img/);
  const tl = tv.views.timeline(txs);
  assert.match(tl, /3 dated transfers/); assert.ok(tl.indexOf('2026-01-02 10:00') < tl.indexOf('2026-01-04 10:00'));
  const ev = tv.views.evidence(txs);
  assert.match(ev, /etherscan/); assert.match(ev, /blockscout/); assert.match(ev, /leads, not proof/);
});

test('empty canvas shows guidance instead of figures', () => {
  const tv = load([], [], null);
  assert.match(tv.views.sankey([]), /Start a canvas/);
  assert.match(tv.views.counterparties([]), /Start a canvas/);
  assert.match(tv.views.timeline([]), /No dated transfers/);
});

test('trace views are loaded after the canvas scripts', () => {
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  assert.ok(html.indexOf('src="traceviz.js"') > html.indexOf('src="flowpro.js"'));
});

test('Trace mounts labels once without replacing fields or existing labels', () => {
  let ready, poll;
  const labels = [];
  const fields = {};
  const stub = {addEventListener() {}};
  fields.fcForm = {setAttribute() {}, insertAdjacentHTML(position) {
    if (position === 'afterend') fields.tvHead = fields.tvPanel = fields.tvStrip = stub;
  }};
  for (const id of ['fcNet', 'fcAddr', 'fcFind']) {
    fields[id] = {value: id, labels: [], before(label) { labels.push(label); }};
  }
  fields.fcFind.labels.push({});
  const ctx = {window: {}, document: {
    addEventListener(event, handler) { if (event === 'DOMContentLoaded') ready = handler; },
    querySelector: () => ({}), createElement: () => ({})
  }, escapeHtml: String, FC: {nodes: new Map()}, fcVisibleTx: () => [], $: id => fields[id],
  setInterval(fn) { poll = fn; return 1; }, clearInterval() {}, setTimeout() {},
  MutationObserver: class { observe() {} }};
  vm.runInNewContext(fs.readFileSync(path.join(root, 'traceviz.js'), 'utf8'), ctx);
  ready();
  poll();
  poll();
  assert.ok(labels.length === 2);
  assert.ok(labels[0].htmlFor === 'fcNet' && labels[0].textContent === 'Network');
  assert.ok(labels[1].htmlFor === 'fcAddr' && fields.fcAddr.value === 'fcAddr');
});
