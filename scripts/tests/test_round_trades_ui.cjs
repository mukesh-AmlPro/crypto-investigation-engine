'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/roundtrades.js'), 'utf8') + ';globalThis.roundTradesHtml',
  {document: {addEventListener() {}}, escapeHtml: esc, fmtTime: v => v, addrLink: (n, a) => esc(a), table: (h, r) => h.map(esc).join(' | ') + r.flat().join(' | ')});
const bad = '<img src=x>', d = {network: 'a', trades: 40, signers: 3, from_block: 1, to_block: 2, from_time: bad, to_time: null, volume: [null, bad], tokens: [{symbol: bad}, {symbol: null}], going_round: 1, going_round_share_percent: '85.6',
  people: [{address: bad, bought: 3, sold: 3, moved: [bad, null], kept_percent: '0.50', round: true, facts: {labels: [{label: bad, classification: bad}], warning: [bad]}}, {address: 'b', bought: 1, sold: 0, moved: [null, null], kept_percent: '100', round: false, facts: null}], sanctions_checked: false, notes: [bad], source: bad, retrieved_at: bad};
test('share, wallets, gaps and hostile text', () => {
  const out = html(d);
  assert.doesNotMatch(out, /<img/); assert.match(out, /85\.6% of the/); assert.match(out, /goes round/); assert.match(out, /1 more wallets/); assert.match(out, /No sanctions list was checked/); assert.match(out, /not checked/);
  assert.match(html({...d, going_round_share_percent: null}), /Too few trades/); assert.match(html({...d, trades: 0}), /nothing is known/);
});
