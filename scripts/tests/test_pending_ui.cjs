'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/pending.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));

const TX = 'ab'.repeat(32);
const PREV = 'cd'.repeat(32);

function workspace(replies) {
  const elements = new Map();
  const calls = [];
  function element(id) {
    if (!elements.has(id)) {
      const classes = new Set(id === 'wPendingCard' ? ['hidden'] : []);
      elements.set(id, {
        innerHTML: '', disabled: false, listeners: {},
        classList: { add: v => classes.add(v), remove: v => classes.delete(v), contains: v => classes.has(v) },
        addEventListener(name, handler) { this.listeners[name] = handler; },
      });
    }
    return elements.get(id);
  }
  const context = {
    $: element, escapeHtml, URLSearchParams,
    document: { addEventListener: (_event, handler) => handler() },
    api: async path => { calls.push(path); const reply = replies.shift(); if (reply instanceof Error) throw reply; return reply; },
  };
  runInNewContext(source, context);
  return { context, element, calls };
}

const snapshot = {
  source: 'Blockstream Esplora', observed_at: '2026-12-10T00:00:00Z', complete: true, limitations: ['Point-in-time.'],
  transactions: [{ txid: TX, fee: '0.000007', inputs: [`${PREV}:1`],
    transfers: [{ direction: 'in', amount: '0.0004', asset: 'BTC' }] }],
};

test('the card appears only for Esplora networks', () => {
  const { context, element } = workspace([]);
  context.pendingCardFor('ethereum', '0x' + '11'.repeat(20));
  assert.equal(element('wPendingCard').classList.contains('hidden'), true);
  context.pendingCardFor('bitcoin', '1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa');
  assert.equal(element('wPendingCard').classList.contains('hidden'), false);
});

test('a lifecycle check sends the inputs seen in the snapshot and renders a replacement', async () => {
  const replaced = { phase: 'REPLACED', conflicting_input: `${PREV}:1`, source: 'Blockstream Esplora', observed_at: 'now',
    replacement: { txid: 'ef'.repeat(32), confirmed: true, block_height: 870001 }, note: 'Conflicting spend.' };
  const { context, element, calls } = workspace([snapshot, replaced]);
  context.pendingCardFor('bitcoin', 'addr');
  await context.loadPending();
  assert.match(element('wPending').innerHTML, new RegExp(`data-lifecycle="${TX}"`));
  assert.match(element('wPending').innerHTML, /in 0\.0004 BTC/);
  await context.checkPendingLifecycle(TX);
  assert.equal(calls[1], `/api/v1/intel/tx-lifecycle/bitcoin/${TX}?inputs=${encodeURIComponent(`${PREV}:1`)}&expect_to=addr&expect_amount=0.0004`);
  const cell = element('pendingPhase-' + TX).innerHTML;
  assert.match(cell, /data-phase="REPLACED"/);
  assert.match(cell, /Replaced by a conflicting spend/);
  assert.match(cell, /confirmed in block 870001/);
});

test('an unavailable provider is shown without claiming a phase', async () => {
  const { context, element } = workspace([snapshot, { phase: 'UNAVAILABLE', reason: 'HTTP 503', note: 'no phase is claimed' }]);
  context.pendingCardFor('bitcoin', 'addr');
  await context.loadPending();
  await context.checkPendingLifecycle(TX);
  assert.match(element('pendingPhase-' + TX).innerHTML, /Provider unavailable: no phase claimed/);
});

test('provider text is escaped and an empty mempool says so', async () => {
  const hostile = { ...snapshot, source: '<img src=x onerror=alert(1)>', transactions: [] };
  const { context, element } = workspace([hostile, new Error('<b>quota</b>')]);
  context.pendingCardFor('bitcoin', 'addr');
  await context.loadPending();
  assert.doesNotMatch(element('wPending').innerHTML, /<img/);
  assert.match(element('wPending').innerHTML, /no unconfirmed transactions/);
  await context.loadPending();
  assert.match(element('wPending').innerHTML, /&lt;b&gt;quota/);
});
