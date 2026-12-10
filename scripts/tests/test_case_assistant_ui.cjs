'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/caseassistant.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const ETH = '0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed';
const TX = '0x' + 'a1'.repeat(32);

function run(overrides = {}) {
  return Object.assign({ id: 'AR-1', network: 'ethereum', address: ETH, status: 'ok', status_note: '', created_by: 'a@x', created_at: '2026-12-10T10:00:00Z',
    engine: 'Rules-based assistant (deterministic rules, no generative AI)', retrieved_at: '2026-12-10T10:00:00Z', result_sha256: 'f'.repeat(64),
    coverage: { transfers_analysed: 12, complete_history: false }, withheld: [{ id: 'F-x', title: 'Ghost <i>' }],
    evidence: [{ id: 'E1', network: 'ethereum', tx_hash: TX, source: 'Blockscout' }],
    findings: [{ id: 'F-dust', title: 'Dust <script>', why: 'tiny', rule: 'r', confidence: 'Low', confidence_basis: 'b',
      alternative_explanations: ['Airdrop'], data_gaps: [], evidence_ids: ['E1'], review: null }] }, overrides);
}

function workspace(replies = []) {
  const elements = new Map();
  const calls = [];
  const notes = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, { value: '', innerHTML: '', textContent: '', disabled: false, addEventListener() {} });
    return elements.get(id);
  };
  const context = { $: element, escapeHtml, document: { addEventListener() {} }, CSS: { escape: s => s },
    table: (h, rows) => `<table>${h.join('|')}${rows.map(r => r.join('|')).join('')}</table>`,
    txLink: (n, h) => `<tx ${h}>`, netName: n => n, fmtTime: v => v, notify: (t, k) => notes.push([t, k]),
    selectedCaseId: 'AML-1', openCase: async () => {},
    api: async (path, options) => { calls.push([path, options && JSON.parse(options.body)]); const r = replies.shift(); if (r instanceof Error) throw r; return r; } };
  runInNewContext(source, context);
  return { context, element, calls, notes };
}

test('pending run shows escaped findings, evidence, engine label and review controls', () => {
  const { context } = workspace();
  const html = context.caseAssistant.runHtml(run());
  assert.doesNotMatch(html, /<script>|<i>/);
  assert.match(html, /Dust &lt;script&gt;/);
  assert.match(html, /no generative AI/);
  assert.match(html, new RegExp(`E1 <tx ${TX}>`));
  assert.match(html, /value="accept" data-ca-finding="F-dust"/);
  assert.match(html, /data-ca-save="AR-1"/);
  assert.match(html, /sample, not full history/);
  assert.match(html, /1 statement\(s\) withheld/);
});

test('provider failure and reviewed findings show no review controls', () => {
  const { context } = workspace();
  const failed = context.caseAssistant.runHtml(run({ status: 'provider_failure', status_note: 'The data source failed. This is not a clean result.', findings: [] }));
  assert.match(failed, /not a clean result/);
  assert.doesNotMatch(failed, /data-ca-save/);
  const done = context.caseAssistant.runHtml(run({ findings: [{ ...run().findings[0], review: { decision: 'rejected', reason: 'payroll <b>', by: 'a@x', at: 't' } }] }));
  assert.match(done, /REJECTED/);
  assert.match(done, /payroll &lt;b&gt;/);
  assert.doesNotMatch(done, /data-ca-save|type="radio"/);
});

test('save sends accepted IDs and reasoned rejections only', async () => {
  const { context, calls, notes } = workspace([{ notes_added: 1, evidence_added: 1 }]);
  const radios = [{ dataset: { caFinding: 'F-dust' }, value: 'accept' }, { dataset: { caFinding: 'F-split' }, value: 'reject' }];
  const box = { querySelectorAll: () => radios, querySelector: () => ({ value: '  Known payroll  ' }) };
  context.document.querySelector = () => box;
  await context.caseAssistant.save('AR-1');
  assert.deepEqual(calls[0], ['/api/v1/cases/AML-1/assistant/runs/AR-1/review', { accept: ['F-dust'], reject: [{ id: 'F-split', reason: 'Known payroll' }] }]);
  assert.match(notes[0][0], /1 finding\(s\) added/);
});

test('a rejection without a reason is refused locally', async () => {
  const { context, calls, notes } = workspace();
  const box = { querySelectorAll: () => [{ dataset: { caFinding: 'F-dust' }, value: 'reject' }], querySelector: () => ({ value: 'no' }) };
  context.document.querySelector = () => box;
  await context.caseAssistant.save('AR-1');
  assert.equal(calls.length, 0);
  assert.equal(notes[0][1], 'error');
});

test('load lists subject and linked wallets once and disables run without wallets', async () => {
  const { context, element } = workspace([{ can_edit: true, network: 'ethereum', subject_address: ETH },
    { items: [{ kind: 'wallet', network: 'ethereum', reference: ETH.toUpperCase().replace('0X', '0x') }, { kind: 'wallet', network: 'polygon', reference: ETH }] },
    { items: [] }]);
  await context.caseAssistant.load('AML-1');
  assert.equal((element('caWallet').innerHTML.match(/<option/g) || []).length, 2);
  assert.match(element('caOut').innerHTML, /has not been run/);
  const second = workspace([{ can_edit: true }, { items: [] }, { items: [] }]);
  await second.context.caseAssistant.load('AML-1');
  assert.equal(second.element('caRun').disabled, true);
});
