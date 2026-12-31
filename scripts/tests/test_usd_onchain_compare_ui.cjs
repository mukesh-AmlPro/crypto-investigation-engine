'use strict';
// S2.15.03: the coin's historical price beside an on-chain price on the transaction page. Synthetic fixture data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function load(apiImpl) {
  const out = {innerHTML: ''};
  let button = null;
  const box = {innerHTML: '', querySelector: sel => sel === '#txUsdCompare' ? out : (button = button || {onclick: null}, /data-usd-compare/.test(box.innerHTML) ? button : null)};
  const urls = [];
  const ctx = {
    escapeHtml: esc,
    document: {getElementById: id => ({txUsd: box})[id] || null},
    api: async url => { urls.push(url); return apiImpl(url); },
    table: (head, rows) => '<table><tr>' + head.map(h => `<th>${h}</th>`).join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</table>',
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(read('usdvalue.js'), ctx);
  return {ctx, box, out, urls, button: () => button};
}

const then = {note: 'Estimate only.', source: {url: 'https://coins.llama.fi', name: 'DefiLlama coins API'}, not_priced: [], error: null,
  total_usd: '5.00', priced: 1, rows: [{asset: 'ETH', amount: '1', usd_price: 5, usd_value: '5.00', price_time: '2023-03-13T08:50:00Z', price_time_delta_seconds: -120}]};
const compared = {asset: 'ETH', state: 'COMPARED', reason: null, difference_percent: '+0.500',
  market: {price: '2010', price_time: '2023-03-13T08:50:00Z'},
  onchain: {state: 'FOUND', price: '2000', pool: '0x' + 'ab'.repeat(20), trade_block: 4990, trade_time: '2023-03-13T08:48:00Z', seconds_before_transaction: 120,
    how_chosen: 'Chosen by AMLPro. Chosen by what the pools hold today, not at the transaction time.', assumptions: ['1 USDC is counted as 1 US dollar.']},
  notes: ['One pool is one market.', 'A difference is a fact to look into, not proof that either price is wrong.'],
  sources: {market: {name: 'DefiLlama coins API'}, onchain: {name: 'Uniswap V3 pool on the blockchain (read by AMLPro)'}}};

test('the value-then view offers the comparison, which asks the compare route only when clicked', async () => {
  const t = load(url => url.includes('/compare/') ? compared : then);
  await t.ctx.loadTxUsd('ethereum', '0xabc');
  assert.match(t.box.innerHTML, /<button type="button" class="btn secondary" data-usd-compare>Compare the coin price with an on-chain price<\/button>/);
  assert.deepEqual(t.urls, ['/api/v1/intel/usd/tx/ethereum/0xabc']);
  await t.button().onclick();
  assert.equal(t.urls[1], '/api/v1/intel/usd/compare/ethereum/0xabc');
  assert.match(t.out.innerHTML, /ETH price then, two sources:<\/b> the market-data price is <b>\+0\.500%<\/b> from the on-chain price/);
  assert.match(t.out.innerHTML, /<td>Uniswap V3 pool on the blockchain \(read by AMLPro\)<\/td><td>\$2,000<\/td><td>2023-03-13 08:48:00 UTC \(2 min before the transaction\)<\/td>/);
  assert.match(t.out.innerHTML, /Assumed: 1 USDC is counted as 1 US dollar\./);
  assert.match(t.out.innerHTML, /not at the transaction time/);
});

test('a reason replaces the difference, and missing values say so', () => {
  const html = load(() => then).ctx.compareHtml({...compared, state: 'NOT_COMPARED', difference_percent: null,
    reason: 'The pool had no trade in the 600 blocks before the transaction.', onchain: {state: 'NOT_FOUND', price: null, pool: null}}, esc);
  assert.match(html, /two sources:<\/b> The pool had no trade in the 600 blocks/);
  assert.doesNotMatch(html, /%<\/b>/);
  assert.match(html, /<td>not available<\/td><td>not available<\/td>/);
  assert.doesNotMatch(html, /Pool <span/);
});

test('text from the answer is escaped', () => {
  const html = load(() => then).ctx.compareHtml({...compared, asset: '<img src=x onerror=1>', notes: ['<script>x</script>'],
    onchain: {...compared.onchain, how_chosen: '<b>x</b>'}}, esc);
  assert.doesNotMatch(html, /<img|<script|<b>x<\/b>/);
  assert.match(html, /&lt;img src=x onerror=1&gt;/);
});

test('a failed request is shown as not available', async () => {
  const t = load(url => { if (url.includes('/compare/')) throw new Error('An on-chain price is read only on EVM networks.'); return then; });
  await t.ctx.loadTxUsd('bitcoin', 'ff');
  await t.button().onclick();
  assert.match(t.out.innerHTML, /On-chain price: not available \(An on-chain price is read only on EVM networks\.\)/);
});

test('value now has no comparison button', () => {
  const t = load(() => then);
  assert.doesNotMatch(t.ctx.compareHtml.toString(), /onclick=/);
  assert.match(read('usdvalue.js'), /\(at === 'then' \? COMPARE_BUTTON : ''\)/);
});
