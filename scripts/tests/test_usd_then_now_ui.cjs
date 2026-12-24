'use strict';
// S2.15.02: "Value then / Value now" on the transaction page. Synthetic fixture data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');

function load(apiImpl) {
  const box = {innerHTML: ''};
  const radio = {checked: false};
  const pick = {querySelector: () => radio, onchange: null};
  const urls = [];
  const ctx = {
    escapeHtml: s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
    document: {getElementById: id => ({txUsd: box, txUsdPick: pick})[id] || null},
    api: async url => { urls.push(url); return apiImpl(url); },
    table: (head, rows) => '<table><tr>' + head.map(h => `<th>${h}</th>`).join('') + '</tr>' +
      rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</table>',
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(read('usdvalue.js'), ctx);
  const choose = async value => { pick.onchange({target: {value}}); await new Promise(r => setImmediate(r)); };
  return {ctx, box, radio, urls, choose};
}

const base = {note: 'Estimate only.', source: {url: 'https://coins.llama.fi', name: 'DefiLlama coins API'}, not_priced: [], error: null};
const then = {...base, total_usd: '5.00', priced: 1, rows: [
  {asset: 'ETH', amount: '1', usd_price: 5, usd_value: '5.00', price_time: '2023-03-13T08:50:00Z', price_time_delta_seconds: -120}]};
const now = {...base, total_usd: '9.00', priced: 1, total_is_partial: true, not_priced: ['NONE'], rows: [
  {asset: 'ETH', amount: '1', usd_price: 9, usd_value: '9.00', price_time: '2026-12-24T10:00:00Z', price_age_seconds: 7500, price_stale: true},
  {asset: 'NONE', amount: '4', usd_value: null}]};

test('the choice exists and is a keyboard-usable radio group', () => {
  const html = read('index.html');
  assert.match(html, /<fieldset id="txUsdPick"[^>]*><legend[^>]*>USD value<\/legend>/);
  assert.match(html, /type="radio" name="txUsdAt" value="then" checked> Value then/);
  assert.match(html, /type="radio" name="txUsdAt" value="now"> Value now/);
});

test('each view is labelled with price time, source and age, and totals are never mixed', async () => {
  const {ctx, box, radio, urls, choose} = load(url => (url.endsWith('?at=now') ? now : then));
  await ctx.loadTxUsd('ethereum', '0xabc');
  assert.equal(radio.checked, true);
  assert.match(box.innerHTML, /<b>Value then: \$5<\/b>/);
  assert.match(box.innerHTML, /Price time: 2023-03-13 08:50:00 UTC\. Source: DefiLlama coins API\./);
  assert.match(box.innerHTML, /<td>2 min before transfer<\/td><td>DefiLlama coins API<\/td>/);
  assert.doesNotMatch(box.innerHTML, /Value now|\$9/);

  await choose('now');
  assert.match(box.innerHTML, /<b>Value now: \$9<\/b>.*partial total/);
  assert.match(box.innerHTML, /<td>2 h 5 min old \(stale\)<\/td>/);
  assert.match(box.innerHTML, /Stale price:/);
  assert.doesNotMatch(box.innerHTML, /Value then|\$5\b|\$14|confidence/);

  await choose('then');
  assert.match(box.innerHTML, /<b>Value then: \$5<\/b>/);
  assert.deepEqual(urls, ['/api/v1/intel/usd/tx/ethereum/0xabc', '/api/v1/intel/usd/tx/ethereum/0xabc?at=now']);
});

test('a missing price says "not available", never 0', async () => {
  const {ctx, box, choose} = load(url => (url.endsWith('?at=now')
    ? {...base, total_usd: null, priced: 0, error: 'DefiLlama prices answered HTTP 429', rows: [{asset: 'X', amount: '4', usd_value: null}]}
    : then));
  await ctx.loadTxUsd('ethereum', '0xabc');
  await choose('now');
  assert.match(box.innerHTML, /<b>Value now: not available<\/b>/);
  assert.match(box.innerHTML, /<tr><td>X<\/td><td>4<\/td>(<td>not available<\/td>){5}<\/tr>/);
  assert.match(box.innerHTML, /HTTP 429/);
  assert.doesNotMatch(box.innerHTML, /\$0/);
});

test('a tiny price is not shown as $0', async () => {
  const {ctx, box} = load(() => ({...base, total_usd: '0.00', priced: 1, rows: [
    {asset: 'DUST', amount: '1', usd_price: 0.0000123456, usd_value: '0.00', price_time: 't', price_time_delta_seconds: 0}]}));
  await ctx.loadTxUsd('ethereum', '0xabc');
  assert.match(box.innerHTML, /<td>\$0\.00001235<\/td><td>under \$0\.01<\/td>/);
  assert.match(box.innerHTML, /<b>Value then: under \$0\.01<\/b>/);
});

test('a failed request says not available, and provider text is escaped', async () => {
  const hostile = '<img src=x onerror=alert(1)>';
  const {ctx, box, choose} = load(url => {
    if (url.endsWith('?at=now')) throw new Error(hostile);
    return {...base, note: hostile, error: hostile, not_priced: [hostile], source: {url: '"><script>', name: hostile},
      total_usd: '1.00', priced: 1, rows: [{asset: hostile, amount: hostile, usd_price: 1, usd_value: '1.00', price_time: hostile}]};
  });
  await ctx.loadTxUsd('ethereum', '0xabc');
  assert.doesNotMatch(box.innerHTML, /<img|<script/);
  await choose('now');
  assert.match(box.innerHTML, /Value now: not available \(&lt;img/);
  assert.doesNotMatch(box.innerHTML, /<img/);
});

test('a late answer for the other choice does not overwrite the current one', async () => {
  let release;
  const {ctx, box, choose} = load(url => (url.endsWith('?at=now') ? new Promise(r => { release = () => r(now); }) : then));
  await ctx.loadTxUsd('ethereum', '0xabc');
  await choose('now');
  await choose('then');
  release();
  await new Promise(r => setImmediate(r));
  assert.match(box.innerHTML, /Value then/);
  assert.doesNotMatch(box.innerHTML, /Value now/);
});
