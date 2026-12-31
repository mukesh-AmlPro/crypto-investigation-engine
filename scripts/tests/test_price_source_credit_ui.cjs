'use strict';
// Every screen that shows a market price names DefiLlama and links to its site (credit promised to DefiLlama, 2027-01-01).
// SYNTHETIC TEST FIXTURE values only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const SOURCE = {name: 'DefiLlama coins API', url: 'https://coins.llama.fi', website: 'https://defillama.com'};
const LINK = '<a href="https://defillama.com" target="_blank" rel="noopener noreferrer">DefiLlama coins API</a>';
const load = file => {
  const ctx = {escapeHtml, fmtTime: t => t, short: v => String(v), addrLink: (n, a, l) => escapeHtml(l), document: {addEventListener() {}, getElementById: () => null},
    table: (head, rows) => rows.map(r => r.join('|')).join('\n')};
  ctx.globalThis = ctx;
  vm.runInNewContext(read(file), ctx);
  return ctx;
};

const wallet = (source = SOURCE) => ({total_usd: '10', total_is_partial: false, missing: [], prices: {source, retrieved_at: 'now', error: null},
  balance: {available: true, source: 'node', retrieved_at: 'now'}, assets: [], spam: [], spam_omitted: 0, volume: {available: false, error: 'x'}, note: 'n'});
const portfolio = (source = SOURCE) => ({counts: {used: 0, empty: 0, unknown: 0}, networks_checked: 0, total_usd: '10', total_is_partial: false,
  prices: {source, error: null}, retrieved_at: 'now', note: 'n', networks: []});
const treasury = (source = SOURCE) => ({network: 'ethereum', address: '0x' + 'a'.repeat(40), period: {coin: null, tokens: {after_block: 1, after_time: null, whole: true}, read_at: 'now'},
  not_read: [], assets: [], spam: [], spam_total: 0, left_out: {}, sanctions_checked: false, recipients_total: 0, recipients: [], payments: [], payments_total: 0, links: {},
  carried_by: {}, holdings: {error: null, assets: [], total_usd: null, note: 'n'}, prices: {source, retrieved_at: 'now', error: null}, notes: [], source: 'node', retrieved_at: 'now'});

test('portfolio, balance, treasury and stablecoin cards link the price source', () => {
  assert.ok(load('portfolio.js').portfolioHtml(portfolio()).includes(`Prices: ${LINK}.`));
  assert.ok(load('balancevolume.js').balanceVolumeHtml(wallet()).includes(`Prices: ${LINK}, read`));
  const t = load('treasury.js').treasuryUi.flowsHtml(treasury());
  assert.ok(t.includes(`prices: ${LINK}`));
  assert.doesNotMatch(t, /\[object Object\]/);
  assert.ok(load('stablecoins.js').stablecoinCheck.html({rows: [], summary: {}, price_source: SOURCE, note: 'n', rule: 'r', taken_at: 'now'}).includes(`Price source: ${LINK}.`));
});

test('the transaction USD panel links the site, not the API host', () => {
  assert.match(read('usdvalue.js'), /href="\$\{esc\(d\.source\.website \|\| d\.source\.url\)\}"/);
});

test('an older answer without a site still links its https address; anything else is plain text', () => {
  const old = {name: 'DefiLlama coins API', url: 'https://coins.llama.fi'};
  assert.ok(load('portfolio.js').portfolioHtml(portfolio(old)).includes('<a href="https://coins.llama.fi"'));
  const bad = load('balancevolume.js').balanceVolumeHtml(wallet({name: '<b>x</b>', url: 'javascript:alert(1)'}));
  assert.doesNotMatch(bad, /<a href|javascript:|<b>x/);
  assert.match(bad, /Prices: &lt;b&gt;x&lt;\/b&gt;, read/);
  assert.match(load('treasury.js').treasuryUi.flowsHtml(treasury('plain name')), /prices: plain name/);
});
