'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const start = source.indexOf('const FREEZE_NETWORKS');
const end = source.indexOf('function renderWallet(p)');
const chunk = source.slice(start, end);

function load(apiImpl) {
  const box = {innerHTML: ''};
  const calls = [];
  const ctx = {
    esc: s => String(s).replace(/</g, '&lt;'), encodeURIComponent,
    document: {getElementById: id => (id === 'wFreeze' ? box : null)},
    api: async url => { calls.push(url); return apiImpl(url); },
  };
  vm.runInNewContext(chunk + '\nthis.freezeHtml = freezeHtml; this.run = stablecoinFreezeFor;', ctx);
  return {ctx, box, calls};
}

test('wallet page shows frozen and clean stablecoins', async () => {
  const {ctx, box, calls} = load(() => ({note: 'n', checks: [
    {token: 'USDT', issuer: 'Tether', frozen: true}, {token: 'USDC', issuer: 'Circle', frozen: false}]}));
  await ctx.run('ethereum', '0xabc');
  assert.deepEqual(calls, ['/api/v1/intel/stablecoin-freeze/ethereum/0xabc']);
  assert.match(box.innerHTML, /USDT · Tether: <b class="bad">Frozen/);
  assert.match(box.innerHTML, /USDC · Circle: <span class="good">Not frozen/);
});

test('unknown read is never shown as not frozen', () => {
  const {ctx} = load(() => ({}));
  const html = ctx.freezeHtml({checks: [{token: 'USDT', issuer: 'Tether', frozen: null}]});
  assert.match(html, /Unknown/);
  assert.doesNotMatch(html, /Not frozen/);
});

test('other networks make no request', async () => {
  const {ctx, calls, box} = load(() => ({}));
  await ctx.run('bitcoin', 'bc1q');
  assert.equal(calls.length, 0);
  assert.equal(box.innerHTML, '');
});

test('errors are shown as unavailable', async () => {
  const {ctx, box} = load(() => { throw new Error('boom'); });
  await ctx.run('tron', 'Txyz');
  assert.match(box.innerHTML, /unavailable: boom/);
});
