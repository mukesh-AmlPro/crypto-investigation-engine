'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const match = source.match(/function defiActivityNarrative\(d\) \{[\s\S]*?\n\}/);
assert.ok(match, 'DeFi narrative formatter exists');

const escapeHtml = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
function render(event, overrides = {}) {
  const context = {
    TX: {network:'ethereum', tx_hash:'0x' + '1'.repeat(64)},
    esc: escapeHtml,
    addrLink: (_network, address) => '<a>' + escapeHtml(address) + '</a>',
    txLink: (_network, hash) => '<a data-tx="' + escapeHtml(hash) + '">transaction</a>',
    defiAmounts: item => Object.entries(item.fields).map(([key, value]) => escapeHtml(key) + ': ' + escapeHtml(value)).join(', '),
    defiParties: item => item.fields.sender ? 'sender: ' + escapeHtml(item.fields.sender) : '',
  };
  const format = runInNewContext(match[0] + '; defiActivityNarrative', context);
  return format(event, overrides);
}

// Synthetic test fixtures validate rendering only; these are not real blockchain evidence.
test('narrative ties decoded event and log index to the transaction evidence link', () => {
  const html = render({events:[{log_index:4,event:'Swap',action:'swap',contract:'0x' + '2'.repeat(40),fields:{amount_in:'12',sender:'0x' + '3'.repeat(40)},attribution:{level:'SIGNATURE ONLY',protocol:'UnverifiedFork'}}]});
  assert.match(html, /Log 4/);
  assert.match(html, /decoded Swap event \(action swap\)/);
  assert.match(html, /data-tx="0x1111111111111111111111111111111111111111111111111111111111111111"/);
  assert.match(html, /amount_in: 12/);
  assert.doesNotMatch(html, /UnverifiedFork/);
  assert.match(html, /no protocol attribution is stated/);
});

test('verified attribution is shown only at official or factory-verified levels', () => {
  const html = render({events:[{log_index:0,event:'Supply',action:'supply',contract:'0x' + '2'.repeat(40),fields:{amount:'9'},attribution:{level:'OFFICIAL CONTRACT',protocol:'Example Protocol',contract_label:'Published deployment'}}]});
  assert.match(html, /Example Protocol/);
  assert.match(html, /OFFICIAL CONTRACT/);
});

test('missing fields and source attribution remain explicit and render safely', () => {
  const html = render({events:[{event:'UnknownEvent',action:'unknown',attribution:null}]});
  assert.match(html, /Log —/);
  assert.match(html, /UNVERIFIED/);
  assert.match(html, /Decoded amounts: unavailable/);
  assert.doesNotMatch(html, /undefined|null/);
});

test('empty decoded event response states its limitation without claiming no DeFi activity', () => {
  const html = render({events:[]});
  assert.match(html, /No catalogued DeFi receipt event was decoded/);
  assert.match(html, /does not establish that the transaction had no DeFi activity/);
});

test('untrusted event names are HTML escaped', () => {
  const html = render({events:[{event:'<img src=x onerror=alert(1)>',action:'swap',fields:{},attribution:{level:'SIGNATURE ONLY'}}]});
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(html, /<img src=x/);
});
