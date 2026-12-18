'use strict';
// S7.21.02: transaction-level result, save status and earlier screenings. Synthetic fixtures only.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/screening.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));

function page() {
  const elements = new Map(), replies = [], calls = [], refreshed = [];
  function element(id) {
    if (!elements.has(id)) {
      const classes = new Set(['hidden']);
      elements.set(id, {
        value: id === 'scTxHash' ? '0xAbC-fixture' : 'bitcoin', innerHTML: '', listeners: {},
        classList: { add: v => classes.add(v), remove: v => classes.delete(v), contains: v => classes.has(v) },
        addEventListener(name, handler) { this.listeners[name] = handler; },
        insertAdjacentHTML(where, html) { this.innerHTML = where === 'afterbegin' ? html + this.innerHTML : this.innerHTML + html; },
      });
    }
    return elements.get(id);
  }
  const ctx = {
    URL, $: element, escapeHtml, fmtTime: v => 'T:' + v,
    document: { addEventListener: (_event, handler) => handler() }, window: { addEventListener() {} },
    setInterval() { return 0; }, download() {}, addrLink: (_n, a) => escapeHtml(a), txLink: (_n, h) => escapeHtml(h),
    table: (_headers, rows) => rows.flat().join(' '),
    api: async (url, options) => {
      calls.push({ url, options });
      const reply = replies.shift();
      if (reply instanceof Error) throw reply;
      return reply;
    },
  };
  ctx.screeningQueue = { refresh: () => refreshed.push(true) };
  runInNewContext(source, ctx);
  return { element, replies, calls, refreshed };
}

const participant = { network: 'bitcoin', address: 'synthetic-participant', status: 'Official Sanctions Match',
  reasons: ['Synthetic <reason>'], data_gaps: [], sanctions: {}, freshness: { screened_at: 's' } };
const screening = over => ({ network: 'bitcoin', tx_hash: '0xabc-fixture', counts: { 'Official Sanctions Match': 1 },
  transaction: { source: 'fixture' }, addresses_screened: 1, invalid_addresses: [], results: [participant],
  note: 'Synthetic note.', overall: { status: 'Official Sanctions Match', reasons: ['1 of 1 screened <b>'] },
  scope: 'Participants\' own transactions were not read.', saved: { status: 'saved', id: 'current' }, ...over });
const submit = { preventDefault() {} };

test('shows the transaction result, its reasons and scope, escaped', async () => {
  const p = page();
  p.replies.push(screening(), { items: [], truncated: false, note: 'Not proof.' });
  await p.element('scTxForm').listeners.submit(submit);
  const html = p.element('scTxResult').innerHTML;
  assert.match(html, /Transaction result:<\/b> <span class="badge b-bad">Official Sanctions Match/);
  assert.match(html, /1 of 1 screened &lt;b&gt;/);
  assert.match(html, /Scope:<\/b> Participants&#39; own transactions were not read/);
  assert.match(html, /first saved screening of this transaction/);
  assert.equal(p.refreshed.length, 1);
});

test('loads earlier screenings of the same transaction, skipping the one just saved', async () => {
  const p = page();
  p.replies.push(screening(), { truncated: true, note: 'Leads, not proof.', items: [
    { id: 'current', status: 'Official Sanctions Match', screened_at: 'now' },
    { id: 'older', status: 'Insufficient Data', screened_at: 'before', participants_truncated: true, sanctions_snapshot_id: 'v<1>' },
    { id: 'oldest', status: 'unknown-status', screened_at: 'long-ago', sanctions_snapshot_id: null }] });
  await p.element('scTxForm').listeners.submit(submit);
  assert.match(p.calls[1].url, /transaction\/history\?network=bitcoin&tx_hash=0xabc-fixture&limit=6$/);
  const html = p.element('scTxResult').innerHTML;
  assert.doesNotMatch(html, /T:now/);
  assert.match(html, /T:before · <span class="badge b-warn">Insufficient Data<\/span> · <span class="badge b-warn">Participant cap reached/);
  assert.match(html, /snapshot v&lt;1&gt;/);
  assert.match(html, /b-warn">Unrecognized result: unknown-status/);
  assert.match(html, /snapshot unavailable/);
  assert.match(html, /Only the most recent screenings are listed/);
});

test('a save failure is shown and no history is requested', async () => {
  const p = page();
  p.replies.push(screening({ saved: { status: 'unavailable', warning: 'Could not be saved.' } }));
  await p.element('scTxForm').listeners.submit(submit);
  const html = p.element('scTxResult').innerHTML;
  assert.match(html, /^<div class="message error">Could not be saved\./);
  assert.match(html, /Official Sanctions Match/);
  assert.equal(p.calls.length, 1);
  assert.equal(p.refreshed.length, 0);
});

test('a failed or malformed history response keeps the screening and says the list is missing', async () => {
  for (const reply of [new Error('offline'), { items: 'bad' }, undefined]) {
    const p = page();
    p.replies.push(screening(), reply);
    await p.element('scTxForm').listeners.submit(submit);
    const html = p.element('scTxResult').innerHTML;
    assert.match(html, /Transaction result:/);
    assert.match(html, /could not be loaded/);
    assert.doesNotMatch(html, /message error/);
  }
});

test('older server responses without a transaction result render as before', async () => {
  const p = page();
  p.replies.push(screening({ overall: undefined, saved: undefined, scope: undefined }));
  await p.element('scTxForm').listeners.submit(submit);
  assert.doesNotMatch(p.element('scTxResult').innerHTML, /Transaction result:/);
  assert.equal(p.calls.length, 1);
});
