'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/simulate.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const A = '0x' + '11'.repeat(20);
const B = '0x' + '22'.repeat(20);

function workspace(replies) {
  const elements = new Map();
  const calls = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, { value: '', innerHTML: '', disabled: false, addEventListener() {} });
    return elements.get(id);
  };
  const context = { $: element, escapeHtml, document: { addEventListener() {} },
    api: async (path, options) => { calls.push([path, options && JSON.parse(options.body)]); const r = replies.shift(); if (r instanceof Error) throw r; return r; } };
  runInNewContext(source, context);
  return { context, element, calls };
}

test('a simulation posts the call and shows prediction, gas and token movement', async () => {
  const { context, element, calls } = workspace([{ outcome: 'success', gas_estimate: 51234, trace_available: true,
    state: 'simulated (read-only prediction, not executed)', block: 'latest', source: 'RPC', limitations: ['Prediction only.'],
    trace: { call_count: 2, reverted_call_count: 0, truncated: false,
      token_transfers: [{ raw_amount: '1000', contract: '0xtok', from_address: A, to_address: '<b>B</b>' }] } }]);
  element('simNet').value = 'zksync-era';
  element('simFrom').value = A; element('simTo').value = B; element('simData').value = '0xa9059cbb';
  await context.runSimulation();
  assert.deepEqual(calls[0], ['/api/v1/intel/execution/zksync-era/simulate', { from: A, to: B, value: '0x0', data: '0xa9059cbb' }]);
  const html = element('simOut').innerHTML;
  assert.match(html, /Would succeed/);
  assert.match(html, /Estimated gas 51234/);
  assert.match(html, /1000 \(raw\)/);
  assert.match(html, /&lt;b&gt;B&lt;\/b&gt;/);
  assert.match(html, /not executed/);
});

test('reverts and missing tracers are stated, not hidden', async () => {
  const { context, element } = workspace([{ outcome: 'reverted', revert_reason: 'Paused', gas_estimate: null,
    gas_estimate_error: 'execution reverted', trace_available: false, trace_note: 'This provider does not expose debug_traceCall.' }]);
  element('simNet').value = 'ethereum';
  element('simFrom').value = A; element('simTo').value = B;
  await context.runSimulation();
  const html = element('simOut').innerHTML;
  assert.match(html, /Would revert/);
  assert.match(html, /<b>Paused<\/b>/);
  assert.match(html, /Gas estimate unavailable: execution reverted/);
  assert.match(html, /does not expose debug_traceCall/);
});

test('bad addresses are refused locally and server errors are escaped', async () => {
  const { context, element, calls } = workspace([new Error('<i>quota</i>')]);
  element('simFrom').value = '0x123'; element('simTo').value = B;
  await context.runSimulation();
  assert.equal(calls.length, 0);
  assert.match(element('simOut').innerHTML, /20-byte addresses/);
  element('simFrom').value = A; element('simNet').value = 'ethereum';
  await context.runSimulation();
  assert.match(element('simOut').innerHTML, /&lt;i&gt;quota/);
  assert.equal(element('simBtn').disabled, false);
});
