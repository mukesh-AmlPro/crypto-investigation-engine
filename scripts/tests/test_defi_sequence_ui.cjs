'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const match = source.match(/function defiSequenceTimeline\(d\) \{[\s\S]*?\n\}/);
assert.ok(match, 'DeFi sequence timeline formatter exists');

const escapeHtml = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
function render(events) {
  const context = {
    TX: {network:'ethereum', tx_hash:'0x' + 'a'.repeat(64)},
    esc: escapeHtml,
    addrLink: (_network, address) => '<a>' + escapeHtml(address) + '</a>',
    txLink: (_network, hash) => '<a data-tx="' + escapeHtml(hash) + '">transaction</a>',
    defiAmounts: event => Object.entries(event.fields || {}).map(([key, value]) => escapeHtml(key) + ': ' + escapeHtml(value)).join(', ') || 'unavailable',
  };
  return runInNewContext(match[0] + '; defiSequenceTimeline', context)({events});
}

// Synthetic fixture events validate ordering and rendering only; they are not real blockchain evidence.
test('receipt events are displayed in log-index order and reference their transaction', () => {
  const html = render([
    {log_index:8,action:'repay',event:'Repay',contract:'0x' + '3'.repeat(40),fields:{amount:'100'}},
    {log_index:2,action:'swap',event:'Swap',contract:'0x' + '4'.repeat(40),fields:{token_in:'0x' + '5'.repeat(40),token_out:'0x' + '6'.repeat(40)}},
    {log_index:1,action:'flash_loan',event:'FlashLoan',contract:'0x' + '7'.repeat(40),fields:{amount:'100'}},
  ]);
  assert.ok(html.indexOf('log 1') < html.indexOf('log 2'));
  assert.ok(html.indexOf('log 2') < html.indexOf('log 8'));
  assert.match(html, /data-tx="0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"/);
  assert.match(html, /candidate route hop 1/);
});

test('borrow and repayment events are not claimed to be linked to a flash loan', () => {
  const html = render([
    {log_index:1,action:'flash_loan',event:'FlashLoan',fields:{asset:'0x' + '1'.repeat(40),amount:'5'}},
    {log_index:2,action:'borrow',event:'Borrow',fields:{amount:'3'}},
    {log_index:3,action:'repay',event:'Repay',fields:{amount:'8'}},
  ]);
  assert.match(html, /Flash-loan event/);
  assert.match(html, /Borrow event; flash-loan relationship unavailable/);
  assert.match(html, /Repayment event; flash-loan relationship unavailable/);
  assert.match(html, /do not prove a borrow\/use\/repay relationship/);
});

test('decoded token-in/out fields are shown; token pairs do not invent swap direction', () => {
  const html = render([
    {log_index:1,action:'swap',event:'Swap',fields:{token_in:'0x' + '1'.repeat(40),token_out:'0x' + '2'.repeat(40)}},
    {log_index:2,action:'swap',event:'Swap',fields:{token0:'0x' + '3'.repeat(40),token1:'0x' + '4'.repeat(40)}},
    {log_index:3,action:'swap',event:'Swap',fields:{}},
  ]);
  assert.match(html, /Observed token fields:/);
  assert.match(html, /Observed pool token pair:/);
  assert.match(html, /swap direction unavailable/);
  assert.match(html, /Token route unavailable in decoded event fields/);
});

test('missing log positions remain unavailable and API list order is preserved', () => {
  const html = render([
    {action:'borrow',event:'Borrow',fields:{amount:'1'}},
    {log_index:6,action:'repay',event:'Repay',fields:{amount:'1'}},
  ]);
  assert.match(html, /log index unavailable/);
  assert.match(html, /API event order is shown and exact positions are unavailable/);
  assert.ok(html.indexOf('Borrow event') < html.indexOf('Repayment event'));
});

test('loan roles stay distinct across pool and vault events without guessing from sender', () => {
  const html = render([
    {action:'flash_loan', fields:{asset:'A', target:'T', initiator:'<I>'}},
    {action:'flash_loan', fields:{token:'B', recipient:'R'}},
    {action:'flash_loan', fields:{sender:'unknownSender', amount0:'2'}},
  ]);
  assert.ok(html.includes('Loan asset: <a>A</a> · Receiver: <a>T</a> · Initiator: <a>&lt;I&gt;</a>'));
  assert.ok(html.includes('Loan asset: <a>B</a> · Receiver: <a>R</a>'));
  assert.match(html, /single asset unavailable · Receiver: unavailable/);
  assert.doesNotMatch(html, /<a>unknownSender|<I>/);
});

test('multiple swaps explain alternative routes without attributing an aggregator', () => {
  const swap = {action:'swap', fields:{}};
  const html = render([swap, {action:'flash_loan'}, swap]);
  assert.match(html, /2 swaps may be separate trades or parts of a split route/);
  assert.match(html, /display order only and do not identify an aggregator/);
  assert.match(html, /candidate route hop 2, continuity unverified/);
  assert.doesNotMatch(render([swap]), /split route/);
});

test('empty responses do not claim no DeFi activity', () => {
  const html = render([]);
  assert.match(html, /No decoded flash-loan, borrow, swap, or repayment event/);
  assert.match(html, /does not establish that no DeFi activity occurred/);
});

test('untrusted event strings are escaped and unrelated events are omitted', () => {
  const html = render([
    {log_index:1,action:'swap',event:'<script>alert(1)</script>',fields:{}},
    {log_index:2,action:'transfer',event:'Transfer',fields:{}},
  ]);
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /Transfer/);
});
