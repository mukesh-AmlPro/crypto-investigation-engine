'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

test('block lookup advertises only supported networks and renders observed or unavailable data', async () => {
  const elements = new Map(), listeners = new Map();
  const calls = [], investigations = [];
  let fail = false;
  function element(id) {
    if (!elements.has(id)) elements.set(id, {
      options: [], addEventListener(name, handler) { this[name] = handler; },
    });
    return elements.get(id);
  }
  const source = readFileSync(join(__dirname, '../../frontend/utilities.js'), 'utf8');
  runInNewContext(source, {
    $: element,
    NETS: [{ id: 'bitcoin', name: 'Bitcoin', capabilities: ['block'] },
      { id: 'solana', name: 'Solana', capabilities: ['history'] }],
    escapeHtml: value => String(value ?? '').replaceAll('<', '&lt;').replaceAll('>', '&gt;'),
    fmtTime: value => value,
    document: { querySelector: () => ({ after() {} }), createElement: () => ({ dataset: {} }),
      getElementById: () => null, addEventListener() {} },
    window: { addEventListener: (event, handler) => listeners.set(event, handler) },
    investigateTx: (network, hash) => investigations.push([network, hash]),
    api: async path => {
      calls.push(path);
      if (fail) throw new Error('Provider unavailable');
      return { height: 0, block_hash: 'observed-hash', previous_hash: null, timestamp: null,
        transaction_count: 1, transaction_hashes: ['fixture-tx'], source: '<Provider>', retrieved_at: '2026-12-08T00:00:00Z',
        coverage_note: 'Finality is unverified.' };
    },
  });
  listeners.get('amlpro:networks-ready')();
  assert.match(element('utBlockNet').innerHTML, /Bitcoin/);
  assert.doesNotMatch(element('utBlockNet').innerHTML, /Solana/);
  assert.equal(element('utBlockBtn').disabled, false);
  element('utBlockNet').value = 'bitcoin';
  element('utBlockHeight').value = '0';
  await element('utBlockForm').submit({ preventDefault() {} });
  assert.deepEqual(calls, ['/api/v1/chains/bitcoin/block/0']);
  assert.match(element('utBlockOut').innerHTML, /observed-hash/);
  assert.match(element('utBlockOut').innerHTML, /Transactions<\/dt><dd[^>]*>1</);
  assert.match(element('utBlockOut').innerHTML, /&lt;Provider&gt;/);
  assert.match(element('utBlockOut').innerHTML, /Finality is unverified/);
  assert.match(element('utBlockOut').innerHTML, /data-net="bitcoin" data-tx="fixture-tx" data-tx-open="investigation"/);
  assert.match(element('utBlockOut').innerHTML, /Showing 1 of 1 transactions/);
  let prevented = false, stopped = false;
  await element('utBlockOut').click({target: {closest: selector => selector === 'button[data-net][data-tx][data-tx-open="investigation"]'
    ? {dataset: {net: 'bitcoin', tx: 'fixture-tx'}} : null},
    preventDefault() { prevented = true; }, stopPropagation() { stopped = true; }});
  assert.deepEqual(investigations, [['bitcoin', 'fixture-tx']]);
  assert.equal(prevented, true);
  assert.equal(stopped, true);
  fail = true;
  await element('utBlockForm').submit({ preventDefault() {} });
  assert.match(element('utBlockOut').innerHTML, /Provider unavailable/);
  assert.equal(element('utBlockBtn').disabled, false);
});

test('the shell transaction drawer leaves Explorer block samples to the investigation handoff', () => {
  const source = readFileSync(join(__dirname, '../../frontend/shell.js'), 'utf8');
  const intercept = source.match(/const t = ev\.target\.closest\('\[data-tx\]'\);\s*if \(([^)]*\)[^)]*)\) return;/);
  assert.ok(intercept, 'shell.js capture-phase [data-tx] interceptor not found');
  assert.match(intercept[1], /t\.dataset\.txOpen === 'investigation'/);
});
