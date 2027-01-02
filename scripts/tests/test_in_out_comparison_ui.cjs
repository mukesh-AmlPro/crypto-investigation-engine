'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = f => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend', f), 'utf8');

test('incoming against outgoing table shows only assets seen both ways and escapes names', () => {
  const src = read('intel.js'), at = src.indexOf('function exposureBreakdownHtml'), end = src.indexOf('function txAddr');
  const ctx = {esc: s => String(s).replace(/</g, '&lt;'), table: (h, rows) => h.join('|') + '\n' + rows.map(r => r.join('|')).join('\n')};
  vm.runInNewContext(src.slice(at, end), ctx);
  const side = {total: 1, transfers: 1, by_category: {service: {value: 1, share_pct: 100}}};
  const html = ctx.exposureBreakdownHtml({note: 'n', source_of_funds: {X: side}, use_of_funds: {}, windows: [],
    in_out_comparison: [{asset: '<b>', incoming: {sanctioned_or_high_risk_pct: 0, unknown_pct: 2}, outgoing: {sanctioned_or_high_risk_pct: null, unknown_pct: null}, reading: 'no value to compare'},
      {asset: 'SPAM', incoming: side, outgoing: null, reading: 'only incoming transfers were sampled'}]});
  assert.match(html, /&lt;b>\|0%\|—\|2%\|—\|no value/);
  assert.doesNotMatch(html, /SPAM/);
  assert.match(html, /1 asset moved in one direction only/);
  assert.doesNotMatch(ctx.exposureBreakdownHtml({note: 'n', source_of_funds: {X: side}, use_of_funds: {}}), /compared with/);
});

test('the exposure table opens the transfers behind a share, except unlabelled ones', () => {
  const src = read('intel.js'), at = src.indexOf('function exposureBreakdownHtml'), end = src.indexOf('function txAddr');
  const ctx = {esc: s => String(s).replace(/</g, '&lt;'), txLink: (n, h) => `[${n}:${h}]`, table: (h, rows) => rows.map(r => r.join('|')).join('\n')};
  vm.runInNewContext(src.slice(at, end), ctx);
  const s = {total: 10, transfers: 30, by_category: {mixer: {value: 2, share_pct: 20, transfers: 25, transactions: ['t1', 't2']}, unknown: {value: 8, share_pct: 80, transfers: 5, transactions: ['t9']}}};
  const html = ctx.exposureBreakdownHtml({note: 'n', source_of_funds: {X: s}, use_of_funds: {}, windows: []}, 'ethereum');
  assert.match(html, /<b>mixer<\/b>: \[ethereum:t1\], \[ethereum:t2\] and others \(25 transfers in all\)/);
  assert.doesNotMatch(html, /t9/);
});

test('a failed transaction shows what it tried to send, and the plain fields name what is unknown', () => {
  const src = read('intel.js'), at = src.indexOf('function txFieldsHtml'), end = src.indexOf('async function investigateTx');
  const ctx = {esc: s => String(s).replace(/</g, '&lt;')};
  vm.runInNewContext(src.slice(at, end), ctx);
  const html = ctx.txFieldsHtml({nonce: 0, type: 2, input_bytes: 0, block_hash: '<x>', log_count: null});
  assert.match(html, /Nonce<\/small><b[^>]*>0</); assert.match(html, /0 bytes/); assert.match(html, /Event logs<\/small><b[^>]*>not given by the source/); assert.match(html, /&lt;x>/);
  assert.equal(ctx.txFieldsHtml(undefined), '');
  assert.match(src, /Attempted, not moved/);
});

test('the incident form offers exactly the kinds the server accepts', () => {
  const py = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../backend/app/incident_response.py'), 'utf8');
  const kinds = [...py.slice(py.indexOf('EMERGENCY = {'), py.indexOf('class Ref')).matchAll(/^    "(\w+)": \[/gm)].map(m => m[1]).sort();
  const js = read('case-members.js'), form = js.slice(js.indexOf('data-role="inc-kind"'), js.indexOf('data-role="inc-net"'));
  assert.deepEqual([...form.matchAll(/option value="(\w+)"/g)].map(m => m[1]).sort(), kinds);
});
