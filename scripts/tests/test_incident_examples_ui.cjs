'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const settle = () => new Promise(resolve => setImmediate(resolve));

function harness(apiImpl) {
  const elements = new Map(), listeners = new Map(), investigations = [], location = { hash: '#overview' };
  function element(id) {
    if (!elements.has(id)) elements.set(id, { options: [], addEventListener(name, handler) { this[name] = handler; } });
    return elements.get(id);
  }
  runInNewContext(readFileSync(join(__dirname, '../../frontend/utilities.js'), 'utf8'), {
    $: element, location,
    NETS: [{ id: 'ethereum', name: 'Ethereum', capabilities: ['block'] }],
    escapeHtml: value => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'),
    fmtTime: value => value,
    document: { querySelector: () => ({ after() {} }), createElement: () => ({ dataset: {} }), getElementById: () => null, addEventListener() {} },
    window: { addEventListener: (event, handler) => listeners.set(event, handler) },
    investigateTx: (network, hash) => investigations.push([network, hash]),
    api: apiImpl,
  });
  return { element, listeners, investigations, location };
}

const PACK = {
  source_repository: 'https://github.com/SunWeb3Sec/DeFiHackLabs', source_commit: 'e5b02c741c30c0cdea450848912b55a8631f3abd',
  license: 'Apache-2.0', verified_at: '2026-12-11', verified_with: 'AMLPro chain adapters',
  analyst_notes: 'Examples are for investigation practice.', hidden_on_disabled_networks: 2,
  entries: [{ id: 'euler-2023', date: '2023-03-13', incident: 'Euler <Finance>', network: 'ethereum',
    tx_hash: '0x' + 'c3'.repeat(32), role: 'Exploit transaction', source_classification: 'Business logic flaw',
    observed: { block: 16817996 }, source_url: 'https://github.com/SunWeb3Sec/DeFiHackLabs/blob/e5b0/src/test/x.sol' }],
};

test('incident examples load only on the Explorer page and hand off to transaction investigation', async () => {
  const calls = [];
  const h = harness(async path => { calls.push(path); return PACK; });
  h.listeners.get('amlpro:networks-ready')(); await settle();
  assert.deepEqual(calls, [], 'examples must not load outside Explorer utilities');

  h.location.hash = '#utilities';
  h.listeners.get('hashchange')(); await settle();
  h.listeners.get('hashchange')(); await settle();
  assert.deepEqual(calls, ['/api/v1/intel/utilities/incident-examples'], 'examples load once');
  const html = h.element('utIncidents').innerHTML;
  assert.match(html, /Euler &lt;Finance&gt;/);
  assert.doesNotMatch(html, /Euler <Finance>/);
  assert.match(html, new RegExp(`data-net="ethereum" data-tx="0x${'c3'.repeat(32)}" data-tx-open="investigation"`));
  assert.match(html, /rel="noopener noreferrer"/);
  assert.match(html, /2 example\(s\) hidden because their network is disabled/);
  assert.match(html, /e5b02c741c30/);

  let prevented = false, stopped = false;
  h.element('utIncidents').click({ target: { closest: s => s === 'button[data-net][data-tx][data-tx-open="investigation"]'
    ? { dataset: { net: 'ethereum', tx: '0x' + 'c3'.repeat(32) } } : null },
  preventDefault() { prevented = true; }, stopPropagation() { stopped = true; } });
  assert.deepEqual(h.investigations, [['ethereum', '0x' + 'c3'.repeat(32)]]);
  assert.equal(prevented && stopped, true);
});

test('a failed load shows the error and retries on the next visit', async () => {
  let fail = true;
  const h = harness(async () => { if (fail) throw new Error('Sign in again'); return { ...PACK, hidden_on_disabled_networks: 0 }; });
  h.location.hash = '#utilities';
  h.listeners.get('hashchange')(); await settle();
  assert.match(h.element('utIncidents').innerHTML, /message error.*Sign in again/);
  fail = false;
  h.listeners.get('hashchange')(); await settle();
  assert.match(h.element('utIncidents').innerHTML, /Euler/);
  assert.doesNotMatch(h.element('utIncidents').innerHTML, /hidden because/);
});
