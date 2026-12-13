'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const match = source.match(/function executionReplayMarkup\(data, network\) \{[\s\S]*?\n\}/);
assert.ok(match, 'execution replay formatter exists');

const escapeHtml = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
function render(data) {
  const context = {
    esc: escapeHtml,
    addrLink: (_network, address) => '<a>' + escapeHtml(address) + '</a>',
  };
  return runInNewContext(match[0] + '; executionReplayMarkup', context)(data, 'ethereum');
}

// Synthetic call frames and movements exercise UI association only; these are not live chain evidence.
test('call-frame timeline groups only transfer evidence carrying the same call index', () => {
  const html = render({
    calls:[
      {index:0,parent_index:null,depth:0,type:'CALL',from:'0x'+'1'.repeat(40),to:'0x'+'2'.repeat(40),value_native:'0',method_id:'0xaabbccdd',reverted:false,log_count:0},
      {index:1,parent_index:0,depth:1,type:'CALL',from:'0x'+'2'.repeat(40),to:'0x'+'3'.repeat(40),value_native:'0',method_id:'0x11223344',reverted:false,log_count:1},
    ],
    internal_transfers:[{call_index:1,from_address:'0x'+'2'.repeat(40),to_address:'0x'+'3'.repeat(40),amount:'0.25',reverted:false}],
    token_transfers:[{call_index:1,contract:'0x'+'4'.repeat(40),from_address:'0x'+'2'.repeat(40),to_address:'0x'+'3'.repeat(40),raw_amount:'900',standard:'ERC-20 Transfer event (decimals not applied)',reverted:false}],
  });
  const frame1 = html.slice(html.indexOf('data-call-index="1"'));
  assert.match(frame1, /0\.25 native/);
  assert.match(frame1, /raw amount/);
  assert.match(frame1, /900/);
  assert.doesNotMatch(html.slice(0, html.indexOf('data-call-index="1"')), /0\.25 native|raw amount/);
  assert.match(html, /intermediate balance\/state snapshots are supplied/);
});

test('call-frame sequence follows returned frame indexes and labels reverted frames', () => {
  const html = render({calls:[
    {index:2,parent_index:1,depth:2,type:'CALL',from:'a',to:'b',value_native:'0',reverted:false},
    {index:0,parent_index:null,depth:0,type:'CALL',from:'a',to:'b',value_native:'0',reverted:false},
    {index:1,parent_index:0,depth:1,type:'DELEGATECALL',from:'a',to:'b',value_native:'0',reverted:true,error:'execution reverted'},
  ]});
  assert.ok(html.indexOf('data-call-index="0"') < html.indexOf('data-call-index="1"'));
  assert.ok(html.indexOf('data-call-index="1"') < html.indexOf('data-call-index="2"'));
  assert.match(html, /Reverted frame — effects did not take effect/);
  assert.match(html, /execution reverted/);
});

test('movements attached to reverted or unmatched frames are excluded from effective replay', () => {
  const html = render({
    calls:[{index:7,parent_index:null,depth:0,type:'CALL',from:'a',to:'b',value_native:'0',reverted:true}],
    internal_transfers:[
      {call_index:7,from_address:'a',to_address:'b',amount:'99',reverted:false},
      {call_index:88,from_address:'a',to_address:'b',amount:'77',reverted:false},
    ],
  });
  assert.doesNotMatch(html, /99 native|77 native/);
  assert.match(html, /2 movement record\(s\) had no safe, non-reverted call-frame match/);
});

test('missing frames and provider truncation remain explicit', () => {
  const html = render({calls:[],internal_transfers:[{call_index:3,amount:'4'}],truncated:true});
  assert.match(html, /No provider call frames were returned/);
  assert.match(html, /Provider trace was truncated/);
  assert.match(html, /No execution replay or intermediate state is available/);
  assert.match(html, /1 movement record/);
});

test('missing frame indexes preserve API order and mark index information unavailable', () => {
  const html = render({calls:[
    {index:null,parent_index:null,depth:0,type:'CALL',from:'a',to:'b',value_native:'0',reverted:false},
    {index:1,parent_index:null,depth:0,type:'CALL',from:'c',to:'d',value_native:'0',reverted:false},
  ]});
  assert.ok(html.indexOf('data-call-index="unavailable"') < html.indexOf('data-call-index="1"'));
  assert.match(html, /frame order shown; one or more frame indexes are unavailable/);
});

test('provider-controlled strings are escaped before rendering', () => {
  const html = render({calls:[
    {index:0,parent_index:null,depth:0,type:'<img src=x>',from:'<svg>',to:'0x'+'1'.repeat(40),value_native:'0',method_id:'<script>',error:'<bad>',reverted:false},
  ]});
  assert.match(html, /&lt;img src=x&gt;/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<img src=x>|<script>/);
});

test('ambiguous and negative indexes cannot attach movements to a frame', () => {
  const html = render({
    calls:[7,7,7,-1,8].map(index => ({index, type:'CALL', reverted:false})),
    internal_transfers:[7,-1,8].map(call_index => ({call_index, amount:String(100 + call_index)})),
    token_transfers:[{call_index:7, contract:'ambiguous-token', raw_amount:'20'}],
  });
  assert.doesNotMatch(html, /107 native|99 native|ambiguous-token/);
  assert.match(html, /108 native/);
  assert.match(html, /3 movement record/);
});
