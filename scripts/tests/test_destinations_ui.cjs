'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const src = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const chunk = src.slice(src.indexOf('function landedHtml(d)'), src.indexOf('function renderTraceTables(t)'));
const ctx = {esc: s => String(s ?? '').replace(/</g, '&lt;'), G: {network: 'ethereum'}, addrLink: (n, a) => `[${a}]`,
  table: (h, rows) => JSON.stringify(rows)};
vm.runInNewContext(chunk + '\nthis.landedHtml = landedHtml;', ctx);

test('destinations table shows entity, share and deposit addresses', () => {
  const html = ctx.landedHtml({available: true, seed_sent: [{asset: 'ETH', amount: '12'}], unlabelled_endpoints: 2, note: 'Not taint-adjusted.',
    categories: [{category: 'exchange', received: [{asset: 'ETH', amount: '8.5', share_of_sent: 70.8}],
      entities: [{entity: '<Binance>', source: 'pack', received: [{asset: 'ETH', amount: '7.5', share_of_sent: 62.5}],
        addresses: [{address: '0xdep', hop: 2, deposits: [{}, {}]}]}]}]});
  assert.match(html, /Seed sent in the first hop: <b>12 ETH/);
  assert.match(html, /&lt;Binance>/);
  assert.match(html, /62.5% of sent/);
  assert.match(html, /\[0xdep\]/);
  assert.match(html, /2 unlabelled end address/);
  assert.match(html, /Not taint-adjusted/);
});

test('backward or empty traces explain themselves', () => {
  assert.match(ctx.landedHtml({available: false, reason: 'forward only'}), /forward only/);
  assert.match(ctx.landedHtml(undefined), /Run a forward trace/);
  assert.match(ctx.landedHtml({available: true, seed_sent: [], categories: [], unlabelled_endpoints: 0, note: 'n'}), /No labelled destination/);
});
