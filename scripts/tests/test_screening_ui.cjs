'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/screening.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));

function dashboard() {
  const elements = new Map();
  const downloads = [];
  const replies = [];
  function element(id) {
    if (!elements.has(id)) {
      const classes = new Set(['hidden']);
      elements.set(id, {
        value: id === 'scTxHash' ? 'tx-hash' : id === 'scAddrs' ? 'wallet' : 'bitcoin',
        listeners: {},
        classList: {
          add: value => classes.add(value),
          remove: value => classes.delete(value),
          contains: value => classes.has(value),
        },
        addEventListener(name, handler) { this.listeners[name] = handler; },
      });
    }
    return elements.get(id);
  }
  runInNewContext(source, {
    URL,
    $: element,
    document: { addEventListener: (_event, handler) => handler() },
    window: { addEventListener() {} },
    setInterval() { return 0; },
    escapeHtml,
    csvEscape: value => '"' + String(value ?? '').replace(/"/g, '""') + '"',
    api: async () => {
      const reply = replies.shift();
      if (reply instanceof Error) throw reply;
      return reply;
    },
    download: (name, data) => downloads.push({ name, data }),
    fmtTime: value => value,
    addrLink: (_network, address) => escapeHtml(address),
    txLink: (_network, hash) => escapeHtml(hash),
    table: (_headers, rows) => rows.flat().join(' '),
  });
  return { element, downloads, replies };
}

const submit = { preventDefault() {} };
const row = {
  network: 'bitcoin',
  address: 'wallet',
  status: 'Insufficient Data',
  status_rank: 6,
  reasons: [' =free-text'],
  sanctions: { classification: 'Insufficient data', confirmed: [], dataset_stale: true,
    dataset_version: {id: 'snapshot-1', source: 'Fixture SDN', sha256: 'a'.repeat(64), retrieved_at: '2026-11-28T00:00:00Z'} },
  labels: [{ label: 'Fixture, "quoted"', source: 'fixture label', classification: 'Review',
    source_url: 'javascript:void(0)' }],
  direct_exposure: [],
  indirect_exposure: [],
  data_gaps: ['Stale dataset'],
  freshness: { screened_at: '2026-12-08T00:00:00Z' },
};

test('transaction export has separate records, plain-text cells and data gaps', async () => {
  const { element, replies, downloads } = dashboard();
  replies.push({ network: 'bitcoin', tx_hash: 'tx-hash', counts: {}, results: [row],
    transaction: { source: 'provider', source_url: 'javascript:void(0)' }, invalid_addresses: [] });
  await element('scTxForm').listeners.submit(submit);
  assert.match(element('scTxResult').innerHTML, /Stale dataset/);
  assert.doesNotMatch(element('scTxResult').innerHTML, /href="javascript:/);
  element('scTxCsv').listeners.click();
  const [header, record] = downloads[0].data.split('\n');
  assert.match(header, /"data_gaps"/);
  assert.match(header, /"sanctions_snapshot_status","transaction_source","transaction_source_url"$/);
  assert.ok(record);
  assert.ok(record.includes('"\' =free-text"'));
  assert.ok(record.includes('"Stale dataset"'));
  assert.ok(record.includes('""quoted""'));
  assert.ok(record.includes('"snapshot-1","Fixture SDN","' + 'a'.repeat(64) + '","2026-11-28T00:00:00Z","stale","provider"'));
});

test('failed address screening invalidates the previous export', async () => {
  const { element, replies, downloads } = dashboard();
  replies.push({ network: 'bitcoin', counts: {}, results: [row], invalid: [] }, new Error('Provider unavailable'));
  await element('scForm').listeners.submit(submit);
  assert.doesNotMatch(element('scResult').innerHTML, /href="javascript:/);
  element('scCsv').listeners.click();
  assert.equal(downloads.length, 1);
  assert.match(downloads[0].data, /"sanctions_snapshot_id"/);
  assert.match(downloads[0].data, /"snapshot-1".*"stale"/);
  await element('scForm').listeners.submit(submit);
  assert.equal(element('scCsv').classList.contains('hidden'), true);
  element('scCsv').listeners.click();
  assert.equal(downloads.length, 1);
});
