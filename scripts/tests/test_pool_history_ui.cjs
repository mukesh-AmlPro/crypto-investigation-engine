'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/poolhistory.js'), 'utf8');
const pack = JSON.parse(readFileSync(join(__dirname, '../../backend/app/intel/label_packs/official_defi.json'), 'utf8'));
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const POOL = '0x' + '9a'.repeat(32);

function workspace(replies = []) {
  const elements = new Map();
  const calls = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, { id, value: '', innerHTML: '', disabled: false, listeners: {},
      addEventListener(name, handler) { this.listeners[name] = handler; } });
    return elements.get(id);
  };
  const context = { $: element, escapeHtml, document: { addEventListener() {} },
    api: async path => { calls.push(path); const r = replies.shift(); if (r instanceof Error) throw r; return r; } };
  runInNewContext(source, context);
  runInNewContext('this.POOL_PROTOCOLS = POOL_PROTOCOLS;', context);
  return { context, element, calls };
}

test('protocol networks match the official contracts in the bundled pack', () => {
  const { context } = workspace();
  const networksFor = label => [...new Set(pack.entries.filter(e => e.label === label).map(e => e.network))].sort();
  assert.deepEqual([...context.POOL_PROTOCOLS['uniswap-v4'].networks].sort(), networksFor('Uniswap V4 PoolManager'));
  assert.deepEqual([...context.POOL_PROTOCOLS['balancer-v2'].networks].sort(), networksFor('Balancer V2 Vault'));
});

test('the request targets the protocol route and renders events, hooks notes and incompleteness', async () => {
  const reply = { scanned_from_block: 100, scanned_to_block: 2099, complete_for_range: false, truncated: true, error: null,
    pool_manager: { label: 'Uniswap V4 PoolManager' }, source: 'RPC', retrieved_at: 'now', limitations: ['Raw units.'],
    events: [{ block: 2000, event: 'Initialize', tx_hash: '0xab', fields: { hooks_note: 'Review the <hooks> contract.' } },
      { block: 1999, event: 'PoolBalanceChanged', tx_hash: '0xcd', fields: { direction: 'join', deltas: ['1', '2'] } }] };
  const { context, element, calls } = workspace([reply]);
  element('phProtocol').value = 'uniswap-v4';
  element('phNet').value = 'ethereum';
  element('phPool').value = POOL.toUpperCase().replace('0X', '0x');
  element('phBlocks').value = '2000';
  await context.readPoolHistory();
  assert.equal(calls[0], `/api/v1/intel/defi/ethereum/v4-pool/${POOL}?blocks=2000`);
  const html = element('phOut').innerHTML;
  assert.match(html, /Incomplete: blocks 100–2099 only, event limit reached/);
  assert.match(html, /Review the &lt;hooks&gt; contract\./);
  assert.match(html, /join · 1, 2/);
  assert.equal(element('phBtn').disabled, false);
});

test('a malformed pool id is refused locally and provider errors are escaped', async () => {
  const { context, element, calls } = workspace([new Error('<b>quota</b>')]);
  element('phProtocol').value = 'balancer-v2';
  element('phPool').value = '0x1234';
  await context.readPoolHistory();
  assert.equal(calls.length, 0);
  assert.match(element('phOut').innerHTML, /64 hexadecimal characters/);
  element('phPool').value = POOL;
  element('phNet').value = 'ethereum';
  element('phBlocks').value = '5000';
  await context.readPoolHistory();
  assert.match(calls[0], /\/balancer-pool\//);
  assert.match(element('phOut').innerHTML, /&lt;b&gt;quota/);
});
