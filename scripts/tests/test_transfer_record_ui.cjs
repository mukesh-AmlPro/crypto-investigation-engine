'use strict';
// Final roadmap, stage 1, W01 on the page: equal transfers stay apart on the canvas, and totals say what they could not count. TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const cut = (s, from, to) => { const a = s.indexOf(from), b = s.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return s.slice(a, b); };
const plain = v => JSON.parse(JSON.stringify(v));

const canvas = (() => {
  const ctx = {tNet: t => t.net};
  vm.runInNewContext(cut(read('flow.js'), '// One transfer: two contracts', 'function fcNodeClass(') + '; this.fcKey = fcKey; this.fcTwins = fcTwins;', ctx);
  return ctx;
})();
const row = (position, more = {}) => ({net: 'eth', tx_hash: 'h', from_address: 'a', to_address: 'b', asset: 'USDT', amount: '5', contract: '0x1', kind: 'token', ...(position ? {position} : {}), ...more});

test('two equal transfers of one transaction get two keys, a repeated row gets none', () => {
  const first = canvas.fcTwins([row('log:3'), row('log:7'), row('log:3')]);
  assert.equal(first.length, 2); assert.equal(new Set(first.map(canvas.fcKey)).size, 2);
  const next = canvas.fcTwins([row('log:7'), row('log:9'), row()], first);
  assert.deepEqual(plain(next.map(t => [t.position, t.twin])), [['log:9', 2]]);
  assert.equal(canvas.fcTwins([row(), row()]).length, 2, 'one page lists both');
  assert.equal(canvas.fcTwins([row()], [row()]).length, 0);
  assert.equal(canvas.fcTwins([{from: 'a', to: 'b', tx_hash: 'h'}, {from: 'a', to: 'c', tx_hash: 'h'}]).length, 2, 'rows of a trace use from and to');
});

test('a fake token with the same symbol and amount is another transfer', () => {
  assert.notEqual(canvas.fcKey(row()), canvas.fcKey(row(null, {contract: '0x2'})));
  assert.equal(canvas.fcKey(row()), canvas.fcKey(row('log:4')), 'the other side of a transfer may come from a source without positions');
});

const intel = read('intel.js');
const ctx = {esc: s => String(s).replace(/</g, '&lt;'), short: s => s, fmtTime: s => s, txLink: (n, h) => `[${h}]`, table: (h, rows) => rows.map(r => r.join('|')).join('\n')};
vm.runInNewContext(cut(intel, '// The busiest 24 hours', 'function exposureBreakdownHtml(') + cut(intel, 'function feeCheckHtml(', 'async function investigateTx('), ctx);

test('the balance line names the state, the reason and every part, and escapes names', () => {
  const check = {asset: 'ETH', state: 'DIFFERENT', detail: 'The balance is 1 ETH higher', in: '5', out: '2', fees: null, expected: '3', balance: '4'};
  const html = ctx.balanceCheckHtml({balance_check: check, unknown_amounts: [{asset: '<ODD>', transfers: 2}]});
  assert.match(html, /<details class="mb" open>.*Does not match the balance/); assert.match(html, /In 5 ETH − out 2 ETH − fees unknown = 3 ETH\. Balance: 4 ETH/);
  assert.match(html, /In no total below, because the amount is unknown: 2 × &lt;ODD>\./);
  assert.match(ctx.balanceCheckHtml({balance_check: {...check, state: 'NOT_CHECKED'}}), /<details class="mb"><summary><strong>Not compared/);
  assert.equal(ctx.balanceCheckHtml({}), '');
});

test('the busiest window and the fee check say what they found', () => {
  const html = ctx.velocityHtml([{asset: 'USDT', contract: null, direction: 'out', window_hours: 24, transfers: 7, amount: '12', from: 'x', to: 'y', share_of_read_percent: '60.0', transaction_hashes: ['1', '2', '3', '4', '5', '6']}], 'eth');
  assert.match(html, /Busiest 24 hours/); assert.match(html, /USDT\|Outgoing\|7\|12\|60\.0%\|/); assert.match(html, /\[5\]<br>and more/);
  assert.match(ctx.feeCheckHtml({state: 'impossible', detail: 'a < b'}), /This record cannot be right.*Check this.*a &lt; b/);
  assert.doesNotMatch(ctx.feeCheckHtml({state: 'matches', detail: 'ok'}), /Check this/); assert.equal(ctx.feeCheckHtml(undefined), '');
});
