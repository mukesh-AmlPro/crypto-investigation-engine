// "Balance and volume" card (S2.15.04): partial totals, unpriced and spam tokens, hostile names, comparison.
'use strict';
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const front = path.join(__dirname, '..', '..', 'frontend');
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = {escapeHtml, short: v => String(v).slice(0, 10), document: {addEventListener() {}},
  table: (head, rows) => rows.length ? '<table>' + head.join('|') + rows.map(r => '<tr>' + r.join('|')).join('') + '</table>' : 'No records'};
context.globalThis = context;
vm.runInNewContext(fs.readFileSync(path.join(front, 'balancevolume.js'), 'utf8'), context);

const evil = '<img src=x onerror=alert(1)>';
const data = {total_usd: '1234567.50', total_is_partial: true, missing: ['1 asset(s) not priced'],
  prices: {source: {name: 'DefiLlama coins API'}, retrieved_at: '2026-12-24T10:00:00Z', error: null},
  balance: {available: true, source: 'node', retrieved_at: '2026-12-24T10:00:00Z'},
  assets: [{asset: 'ETH', contract: null, amount: '2', usd_value: '1234567.50', price_time: '2026-12-24T09:59:00Z', price_stale: true},
    {asset: evil, contract: '"><svg>', amount: '5', usd_value: null, not_priced_reason: 'price unavailable'}],
  spam: [{asset: evil, contract: 'x', amount: '1', reason: 'possible fake'}], spam_omitted: 0,
  volume: {available: true, transfers: 3, first_seen: '2026-01-01T00:00:00Z', last_seen: '2026-02-01T00:00:00Z', complete_history: false,
    noise_left_out: 0, rows: [{asset: evil, contract: null, incoming: '123456789012345678901234567890.5', outgoing: '0', in_count: 1, out_count: 0}],
    spam_rows: [], rows_omitted: 0}, note: 'A balance is what the address holds.'};

const html = context.balanceVolumeHtml(data);
assert.ok(!html.includes('<img'), 'chain text is escaped');
assert.ok(!html.includes('"><svg'), 'contract text is escaped');
assert.ok(html.includes('Partial total: $1,234,567.50'));
assert.ok(html.includes('not priced: price unavailable') && !html.includes('$0'));
assert.ok(html.includes('stale price') && html.includes('DefiLlama coins API') && html.includes('2026-12-24 10:00:00 UTC'));
assert.ok(html.includes('not lifetime totals') && html.includes('123456789012345678901234567890.5'));
assert.ok(html.includes('not valued'));

const failed = context.balanceVolumeHtml({...data, total_usd: null, assets: [], spam: [], balance: {available: false, error: 'node down'},
  volume: {available: false, error: 'explorer down'}});
assert.ok(failed.includes('Total value: not available') && failed.includes('node down') && failed.includes('Volume unavailable: explorer down'));

const diff = context.balanceCompareHtml({first: {taken_at: '2026-01-01T00:00:00Z'}, second: {taken_at: '2026-02-01T00:00:00Z'},
  rows: [{asset: evil, contract: null, before: '1', after: null, change: null}], note: 'n'});
assert.ok(!diff.includes('<img') && diff.includes('unknown'));

const index = fs.readFileSync(path.join(front, 'index.html'), 'utf8');
for (const id of ['bvCard', 'bvLoad', 'bvSave', 'bvOut', 'bvCompare']) assert.ok(index.includes(`id="${id}"`), id);
assert.ok(index.includes('balancevolume.js'));
console.log('balance and volume card: ok');

const omitted = context.balanceVolumeHtml({...data, volume: {...data.volume,
  rows: [{asset: 'NFT', contract: 'Mint', token_id: 0, incoming: '1', outgoing: '0', in_count: 1, out_count: 0}],
  volume_exclusions: {unsettled: 2, invalid_amount: 3, missing_identity: 4}}});
assert.match(omitted, /NFT.*#0/);
assert.match(omitted, /2 unsettled/);
assert.match(omitted, /3 invalid/);
assert.match(omitted, /4 without/);
