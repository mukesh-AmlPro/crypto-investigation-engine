'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/portfolio.js'), 'utf8') + ';globalThis.portfolioHtml',
  {escapeHtml: esc, fmtTime: t => t, table: (h, rows) => rows.flat().join(' | ')});
const bad = '<img src=x>';
test('unknown networks are never shown as empty', () => {
  const out = html({counts: {used: 1, empty: 1, unknown: 1}, networks_checked: 3, total_usd: '1407040.84', total_is_partial: true, prices: {source: {name: 'P'}, error: null}, retrieved_at: 'now', note: bad,
    networks: [{network: 'a', network_name: bad, state: 'used', kind: 'wallet', transactions_sent: 0, usd_value: '1407040.84', assets: [{asset: bad, amount: '1'}], missing: []},
      {network: 'b', network_name: 'Silent', state: 'unknown', kind: null, transactions_sent: null, usd_value: null, assets: [], missing: ['ETH balance']},
      {network: 'c', network_name: 'Quiet', state: 'empty', kind: 'wallet', transactions_sent: 0, usd_value: null, assets: [], missing: []}]});
  assert.doesNotMatch(out, /<img/);
  assert.match(out, /\$1,407,040\.84 \(partly unknown\)/);
  assert.match(out, /1 did not answer/);
  assert.match(out, /Silent \| <div class="hint">Not read: ETH balance/);
  assert.match(out, /nothing sent: Quiet\./);
});
