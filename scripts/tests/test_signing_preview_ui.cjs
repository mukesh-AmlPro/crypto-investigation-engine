'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const src = read('signing-preview.js'), page = read('index.html');
const card = page.slice(page.indexOf('id="spCard"'), page.indexOf('<h2>Monitored Safes</h2>'));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = {document: {addEventListener() {}}, escapeHtml: esc,
  addrLink: (n, a, l) => `<button data-investigate="${esc(a)}">${esc(l || a)}</button>`,
  table: (h, rows) => h.map(esc).join('|') + rows.map(r => r.join('|')).join('\n')};
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const {resultHtml, requestBody} = ctx.signingPreview;

const EVIL = '<img src=x onerror=alert(1)>';
const result = (over = {}) => ({network: 'ethereum', summary: 'AMLPro found no warning sign in the parts it could read. This is not an approval to sign.',
  counts: {critical: 0, high: 0, medium: 0, info: 0}, effects: [], findings: [], calls: [], typed_data: null, not_checked: [], limits: ['Not simulated.'],
  statement: 'Reads only.', methodology: 'signing-preview-0.1', ...over});

test('every server value is escaped', () => {
  const html = resultHtml(result({summary: EVIL, effects: [{text: EVIL}], not_checked: [EVIL], limits: [EVIL], statement: EVIL, methodology: EVIL,
    findings: [{severity: EVIL, text: EVIL, evidence: {[EVIL]: EVIL, list: [EVIL]}}],
    calls: [{where: EVIL, function: EVIL, contract: EVIL, status: EVIL}], typed_data: {fields: [{name: EVIL, type: EVIL, value: EVIL}]}}));
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&lt;img/);
});

test('an empty result is not presented as cleared', () => {
  const html = resultHtml(result());
  assert.match(html, /not an approval to sign/);
  assert.match(html, /could not decode any effect/);
  assert.doesNotMatch(html, /\bsafe\b|low risk|no risk|b-ok/i);
});

test('page text never calls a request safe', () => {
  assert.ok(card.length > 500);
  for (const text of [card, src]) assert.doesNotMatch(text, /\bsafe\b|low risk|no risk|b-ok/i);
});

test('serious findings are marked and evidence addresses are links', () => {
  const a = '0x' + 'ab'.repeat(20);
  const html = resultHtml(result({counts: {critical: 0, high: 1, medium: 0, info: 0}, findings: [{severity: 'high', text: 'x', evidence: {spender: a, token: null}}]}));
  assert.match(html, /message error/);
  assert.match(html, /Serious/);
  assert.match(html, new RegExp(`data-investigate="${a}"`));
  assert.doesNotMatch(html, /null/);
});

test('the request keeps large numbers exact and leaves empty fields out', () => {
  const typed = '{"value": 115792089237316195423570985008687907853269984665640564039457584007913129639935}';
  assert.deepEqual(JSON.parse(JSON.stringify(requestBody({network: 'base', kind: 'typed', typed, to: '0x1'}))), {network: 'base', typed_data: typed});
  assert.deepEqual(JSON.parse(JSON.stringify(requestBody({network: 'base', kind: 'transaction', data: '0x12\n34', max: '1.5', decimals: '6', action: 'send'}))),
    {network: 'base', transaction: {value: '0', data: '0x1234'}, expected: {action: 'send', max_amount: '1.5', token_decimals: 6}});
});

test('every field has a label, and there are no inline handlers', () => {
  const ids = [...card.matchAll(/<(?:input|select|textarea)[^>]*id="(\w+)"/g)].map(m => m[1]);
  assert.ok(ids.length >= 12);
  for (const id of ids) assert.match(card, new RegExp(`<label[^>]*for="${id}"`));
  assert.doesNotMatch(card, /\son\w+=/);
  assert.match(page, /<script src="signing-preview\.js" defer>/);
});

test('S4.12.02: a simulation is shown first, escaped, and a missing one is no good result', () => {
  const one = {asset: EVIL, contract: '0x' + 'aa'.repeat(20), direction: 'out', amount: '5', measured: false, named_by: 'the token itself'};
  const html = resultHtml(result({simulation: {state: 'would_succeed', block: 9, node: EVIL, changes: [one, {...one, direction: 'in', measured: true, named_by: 'issuer list'}],
    receivers: [{address: '0x' + 'bb'.repeat(20), asset: EVIL, amount: EVIL}], approvals: [{spender: EVIL, contract: EVIL, what: EVIL}]}}));
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /−5.*name written by the token itself.*balance not read/s);
  assert.ok(html.indexOf('What would change right now') < html.indexOf('What this request would do'));
  assert.match(html, /Nothing was signed or sent/);
  const none = resultHtml(result({simulation: {state: 'not_simulated', reason: EVIL}}));
  assert.match(none, /Not simulated: &lt;img/);
  assert.match(resultHtml(result({simulation: {state: 'would_fail', reason: 'x', block: 1}})), /Would fail/);
  assert.doesNotMatch(resultHtml(result()), /simulation/i);
});

test('the second button simulates; it is switched off for messages', () => {
  assert.match(card, /id="spSimulate"/);
  assert.match(card, /Nothing is signed or sent/);
  assert.match(src, /'spSimulate'.*disabled = typed|\$\('spSimulate'\)\.disabled = typed/s);
});
