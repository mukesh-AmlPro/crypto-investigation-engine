'use strict';
// S2.15.01: the transaction USD panel shows per-row price confidence and the lowest level. Synthetic fixture data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/usdvalue.js'), 'utf8');

function load(apiImpl) {
  const box = {innerHTML: ''};
  const ctx = {
    escapeHtml: s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
    encodeURIComponent, Number,
    document: {getElementById: id => (id === 'txUsd' ? box : null)},
    api: async url => apiImpl(url),
    table: (head, rows) => '<table><tr>' + head.map(h => `<th>${h}</th>`).join('') + '</tr>' +
      rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</table>',
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(source, ctx);
  return {ctx, box};
}

const base = {note: 'Estimated.', source: {url: 'https://coins.llama.fi', name: 'DefiLlama coins API'}, not_priced: [], error: null};

test('per-row confidence, its reasons and the lowest level are shown', async () => {
  const {ctx, box} = load(() => ({...base, total_usd: '10.00', priced: 2, rows: [
    {asset: 'ETH', amount: '1', usd_price: 5, usd_value: '5.00', price_time: 't', price_confidence: {level: 'high', reasons: []}},
    {asset: 'DAI', amount: '5', usd_price: 1, usd_value: '5.00', price_time: 't',
      price_confidence: {level: 'low', reasons: ['quote_more_than_3h_from_transaction']}}],
    price_confidence: {high: 1, medium: 0, low: 1, lowest: 'low', method: 'Rule text.'}}));
  await ctx.loadTxUsd('ethereum', '0xabc');
  assert.match(box.innerHTML, /<th>Price confidence<\/th>/);
  assert.match(box.innerHTML, /<td>high<\/td>/);
  assert.match(box.innerHTML, /<td>low \(quote more than 3h from transaction\)<\/td>/);
  assert.match(box.innerHTML, /Lowest price confidence: <b>low<\/b> \(high 1, medium 0, low 1\)\. Rule text\./);
});

test('older responses without confidence still render and show no summary', async () => {
  const {ctx, box} = load(() => ({...base, total_usd: '5.00', priced: 1, rows: [
    {asset: 'ETH', amount: '1', usd_price: 5, usd_value: '5.00', price_time: 't'}]}));
  await ctx.loadTxUsd('ethereum', '0xabc');
  assert.match(box.innerHTML, /<td>—<\/td>/);
  assert.doesNotMatch(box.innerHTML, /Lowest price confidence/);
});

test('confidence text from the server is escaped', async () => {
  const {ctx, box} = load(() => ({...base, total_usd: '5.00', priced: 1, rows: [
    {asset: 'ETH', amount: '1', usd_price: 5, usd_value: '5.00', price_time: 't', price_confidence: {level: '<img>', reasons: []}}],
    price_confidence: {high: 0, medium: 0, low: 0, lowest: '<script>', method: '<b>x</b>'}}));
  await ctx.loadTxUsd('ethereum', '0xabc');
  assert.doesNotMatch(box.innerHTML, /<img>|<script>|<b>x<\/b>/);
});
