'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

// Pull the two small helpers out of flow.js without loading the whole canvas.
const src = readFileSync(join(__dirname, '../../frontend/flow.js'), 'utf8');
test('transfer focus respects live motion changes while centering and selecting the node', () => {
  // The handler moves the view with fcGoTo, the same path as "Go to address" (S12.20.04).
  const goTo = src.slice(src.indexOf('function fcGoTo(id)'), src.indexOf('function fcFillJump()'));
  const handler = goTo + src.slice(src.indexOf("$('fcTransfers').addEventListener('click'"), src.indexOf('function fcInitCompare'));
  let click, reduced = false;
  const scrolls = [], selected = [];
  const canvas = {nodes: new Map([['a', {id: 'a', x: 10, y: 20}]]), view: {k: 2}};
  const elements = {
    fcTransfers: {addEventListener(type, fn) { assert.equal(type, 'click'); click = fn; }},
    fcWrap: {clientWidth: 400, clientHeight: 300}
  };
  const browser = {
    matchMedia(query) {
      assert.equal(query, '(prefers-reduced-motion: reduce)');
      return {matches: reduced};
    },
    scrollTo(options) { scrolls.push(options); }
  };
  new Function('$', 'FC', 'window', 'fcApplyView', 'fcSelectNode', 'fcRestoreGraphFocus', handler)(
    id => elements[id], canvas, browser, () => {}, id => selected.push(id), () => {});
  const focus = id => click({target: {closest: () => ({dataset: {fcfocus: id}})}});
  focus('a');
  reduced = true;
  focus('missing');
  focus('a');
  reduced = false;
  focus('a');
  assert.deepEqual(canvas.view, {x: 180, y: 110, k: 2});
  assert.deepEqual(selected, ['a', 'a', 'a']);
  assert.deepEqual(scrolls, ['smooth', 'instant', 'smooth'].map(behavior => ({top: 0, behavior})));
});

const start = src.indexOf('const FC_EVM_RE');
const end = src.indexOf('async function fcLoad');
const helpers = new Function(src.slice(start, end) + '; return { fcAddr, fcNormalise };')();

test('EVM addresses are compared in lower case; other chains keep their case', () => {
  assert.equal(helpers.fcAddr('0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045'), '0xd8da6bf26964af9d7eed9e03e53415d37aa96045');
  assert.equal(helpers.fcAddr('1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa'), '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa');
  assert.equal(helpers.fcAddr('TJRabPrwbZy45sbavfcjinPJC18kjpRTv8'), 'TJRabPrwbZy45sbavfcjinPJC18kjpRTv8');
});

test('flow responses are normalised so transfers connect to the wallet node', () => {
  const d = helpers.fcNormalise({ address: '0xd8da6bf26964af9d7eed9e03e53415d37aa96045',
    transfers: [{ from_address: '0xD46fdae06E6d6f83b9C0Cf97e12e08eD1edaac63', to_address: '0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045' }],
    counterparties: [{ address: '0xD46fdae06E6d6f83b9C0Cf97e12e08eD1edaac63' }],
    node_info: { '0xD46fdae06E6d6f83b9C0Cf97e12e08eD1edaac63': { labels: [] } } });
  assert.equal(d.transfers[0].to_address, d.address);
  assert.equal(d.counterparties[0].address, d.transfers[0].from_address);
  assert.ok(d.node_info['0xd46fdae06e6d6f83b9c0cf97e12e08ed1edaac63']);
});

test('related addresses group transfers per counterparty, busiest first', () => {
  const numSrc = 'const fcNum = v => { const n = parseFloat(v); return isFinite(n) ? n : 0; };\n';
  assert.ok(src.includes(numSrc.trim()), 'fcNum definition changed: update this test');
  const relSrc = src.slice(src.indexOf('function fcRelated'), src.indexOf('function fcRelatedHtml'));
  const { fcRelated } = new Function(numSrc + relSrc + '; return { fcRelated };')();
  const A = '0xa', B = '0xb', C = '0xc';
  const rows = fcRelated({ transfers: [
    { from_address: B, to_address: A, asset: 'ETH', amount: '1', timestamp: '2026-01-01' },
    { from_address: A, to_address: B, asset: 'USDC', amount: '5', timestamp: '2026-01-03' },
    { from_address: A, to_address: C, asset: 'ETH', amount: '2', timestamp: '2026-01-02' },
    { from_address: A, to_address: A, asset: 'ETH', amount: '9', timestamp: '2026-01-04' },
    { from_address: '0xz', to_address: '0xy', asset: 'ETH', amount: '9', timestamp: '2026-01-05' }] }, A);
  assert.equal(rows.length, 2);
  assert.equal(rows[0].address, B);
  assert.equal(rows[0].in, 1); assert.equal(rows[0].out, 1);
  assert.equal(rows[0].last, '2026-01-03');
  assert.equal(rows[0].assets.get('USDC'), 5);
  assert.equal(rows[1].address, C);
});

test('connections are numbered by their first transfer', () => {
  const s = readFileSync(join(__dirname, '../../frontend/flow.js'), 'utf8');
  const a = s.indexOf('function fcFirstTime'), b = s.indexOf('// Add one transaction');
  const { fcEdgeOrder } = new Function(s.slice(a, b) + '; return { fcEdgeOrder };')();
  const order = fcEdgeOrder([
    { key: 'late', txs: [{ timestamp: '2026-03-01' }] },
    { key: 'early', txs: [{ timestamp: '2026-02-01' }, { timestamp: '2026-01-05' }] },
    { key: 'undated', txs: [{}] }]);
  assert.equal(order.get('early'), 1);
  assert.equal(order.get('late'), 2);
  assert.equal(order.get('undated'), 3);
});

test('graph comparison reports only exact shared neighbors with transaction provenance', () => {
  const a = 'eth|0xa', b = 'eth|0xb', shared = 'eth|0xshared';
  const selected = new Set([a, b]);
  const records = [
    {net:'eth', from_address:'0xa', to_address:'0xshared', tx_hash:'tx-a', asset:'ETH', amount:'2', source:'provider-a'},
    {net:'eth', from_address:'0xb', to_address:'0xshared', tx_hash:'tx-b', asset:'USDC', amount:'5', source:'provider-b'},
    {net:'eth', from_address:'0xa', to_address:'0xonly-a', tx_hash:'tx-c'},
    {net:'eth', from_address:'0xa', to_address:'0xb', tx_hash:'between-selected-wallets'},
    {net:'eth', from_address:'0xa', to_address:'0xa', tx_hash:'self'},
    {net:'eth', from_address:'0xb', to_address:'0xshared'} // no hash remains a record, with missing provenance visible
  ];
  const source = src.slice(src.indexOf('function fcCompareEvidence'), src.indexOf('// ------------------------------------------------------------------ render'));
  const helper = new Function(source + '; return fcCompareEvidence;')();
  const result = helper([...selected], records, (network,address) => network + '|' + address);
  assert.equal(result.length, 1);
  assert.equal(result[0].counterparty_id, shared);
  assert.deepEqual(result[0].wallet_ids.sort(), [a,b]);
  assert.deepEqual(result[0].evidence.map(x => x.tx_hash), ['tx-a','tx-b',null]);
  assert.deepEqual(result[0].evidence.map(x => x.source), ['provider-a','provider-b',null]);
  assert.deepEqual(result[0].evidence.map(x => x.direction), ['outgoing','outgoing','outgoing']);
});

test('graph comparison keeps network-qualified addresses distinct and ignores malformed records', () => {
  const source = src.slice(src.indexOf('function fcCompareEvidence'), src.indexOf('// ------------------------------------------------------------------ render'));
  const helper = new Function(source + '; return fcCompareEvidence;')();
  const result = helper(['eth|0xa', 'btc|A'], [
    {net:'eth', from_address:'0xa', to_address:'0xsame', tx_hash:'e'},
    {net:'btc', from_address:'A', to_address:'0xsame', tx_hash:'b'},
    {net:'eth', from_address:'0xa', to_address:'0xsame'}, 
    {from_address:'x',to_address:'y',tx_hash:'missing-network'}
  ], (network,address) => network + '|' + address);
  assert.equal(result.length, 0);
});

test('compare UI labels limits, loaded-graph scope and unavailable confidence', () => {
  assert.match(src, /Compare up to three wallets at a time/);
  assert.match(src, /Coverage is limited to transfer records loaded in this graph/);
  assert.match(src, /confidence not assessed/);
  assert.match(src, /does not establish common control or causal linkage/);
});
