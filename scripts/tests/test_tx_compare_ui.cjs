'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const box = {document: {addEventListener() {}}, escapeHtml: esc, NET_BY: {ethereum: {family: 'EVM'}, optimism: {family: 'EVM'}, bitcoin: {family: 'UTXO'}}, netName: n => n, fmtTime: t => t, short: s => s,
  addrLink: (n, a) => esc(a), txLink: (n, h) => esc(h), table: (h, rows) => rows.flat().join(' | '), Date, BigInt};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/txcompare.js'), 'utf8'), box);
const tx = (extra = {}) => ({network: 'ethereum', tx_hash: '0x1', status: 'success', block: 5, timestamp: '2026-01-01T00:00:00Z', from: '0xAa', to: '0xbb', fee: '1', fee_asset: 'ETH', risk: {}, parties: [],
  transfers: [{from_address: '0xAa', to_address: '0xbb', asset: 'ETH', amount: '0.1'}, {from_address: '0xAa', to_address: '0xcc', asset: 'ETH', amount: '0.2'}], ...extra});
const plain = v => JSON.parse(JSON.stringify(v));

test('amounts are added exactly and shared addresses keep their roles', () => {
  const r = plain(box.txCompare(tx(), tx({tx_hash: '0x2', from: '0xBB', to: '0xdd', timestamp: '2026-01-01T01:00:00Z', transfers: [{from_address: '0xBB', to_address: '0xdd', asset: 'ETH', amount: '0.300000000000000001'}]})));
  assert.deepEqual(r.assets, [{asset: 'ETH', contract: null, first: '0.3', second: '0.300000000000000001', difference: '0.000000000000000001'}]);
  assert.deepEqual(r.shared.map(s => [s.address, s.first, s.second]), [['0xbb', ['called or paid address', 'paid to'], ['sender of the transaction', 'paid from']]]);
  assert.equal(r.seconds, 3600); assert.equal(r.same_block, true);
});
test('two tokens with one symbol, unknown amounts and failed rows are not mixed', () => {
  const token = (contract, amount, extra) => ({from_address: 'x', to_address: 'y', asset: 'USDT', contract, amount, ...extra});
  assert.deepEqual(plain(box.txCompare(tx({transfers: [token('0x01', '5')]}), tx({tx_hash: '0x2', transfers: [token('0x02', '5')]})).assets), []);
  assert.equal(box.txCompare(tx({transfers: [token('0x01', null)]}), tx({tx_hash: '0x2', transfers: [token('0x01', '5')]})).assets[0].difference, null);
  assert.equal(box.txCompare(tx({transfers: [token('0x01', '5', {status: 'failed'}), token('0x01', '7')]}), tx({tx_hash: '0x2', transfers: [token('0x01', '7')]})).assets[0].difference, '0');
  assert.deepEqual(plain(box.txCompare(tx({status: 'failed'}), tx({tx_hash: '0x2'})).assets), []);
});
test('networks with other address forms are not compared, and the same hash is refused', () => {
  const r = box.txCompare(tx(), tx({network: 'bitcoin', tx_hash: 'f'}));
  assert.equal(r.comparable, false); assert.equal(r.shared.length, 0); assert.equal(r.same_block, false);
  assert.match(box.txCompareHtml(tx(), tx({tx_hash: '0X1'})), /same transaction/);
  assert.match(box.txCompareHtml(tx(), tx({network: 'optimism'})), /contract can belong to someone else/);
});
test('chain text is escaped and missing data is said', () => {
  const bad = '<img src=x>', out = box.txCompareHtml(tx({from: bad, status: bad}), tx({tx_hash: '0x2', from: bad, timestamp: null, transfers: [{asset: bad, amount: bad}], risk: {headline: bad}}));
  assert.doesNotMatch(out, /<img/); assert.match(out, /time between them is unknown/);
});
