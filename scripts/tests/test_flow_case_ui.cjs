'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

// Pull the two small helpers out of flow.js without loading the whole canvas.
const src = readFileSync(join(__dirname, '../../frontend/flow.js'), 'utf8');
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

test('related addresses group transfers by counterparty, busiest first', () => {
  const s = readFileSync(join(__dirname, '../../frontend/flow.js'), 'utf8');
  const a = s.indexOf('function fcRelated'), b = s.indexOf('function fcRelatedHtml');
  const fcNum = v => Number(v) || 0;
  const fcRelated = new Function('fcNum', s.slice(a, b) + '; return fcRelated;')(fcNum);
  const A = '0xaaa', B = '0xbbb', C = '0xccc';
  const rows = fcRelated({ transfers: [
    { from_address: B, to_address: A, asset: 'ETH', amount: '1', timestamp: '2026-01-01' },
    { from_address: A, to_address: B, asset: 'USDC', amount: '5', timestamp: '2026-01-03' },
    { from_address: A, to_address: C, asset: 'ETH', amount: '2', timestamp: '2026-01-02' },
    { from_address: A, to_address: A, asset: 'ETH', amount: '9', timestamp: '2026-01-04' },
    { from_address: B, to_address: C, asset: 'ETH', amount: '9', timestamp: '2026-01-05' }] }, A);
  assert.deepEqual(rows.map(r => [r.address, r.in, r.out, r.txs.length]), [[B, 1, 1, 2], [C, 0, 1, 1]]);
  assert.equal(rows[0].last, '2026-01-03');
  assert.equal(rows[0].assets.get('USDC'), 5);
});
