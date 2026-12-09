'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/caseintake.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const ETH = '0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed';

function workspace(replies) {
  const elements = new Map();
  const calls = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, { value: '', innerHTML: '', addEventListener() {} });
    return elements.get(id);
  };
  const opened = [];
  const context = { $: element, escapeHtml, document: { addEventListener() {} },
    api: async (path, options) => { calls.push([path, JSON.parse(options.body)]); const r = replies.shift(); if (r instanceof Error) throw r; return r; },
    refreshCases: async () => {}, openCase: async id => opened.push(id) };
  runInNewContext(source, context);
  return { context, element, calls, opened };
}

test('preview lists candidates with escaped references and a network choice', async () => {
  const { context, element } = workspace([{ truncated: false, note: 'Format only; <not> a finding.',
    candidates: [{ kind: 'wallet', reference: ETH, networks: ['ethereum', 'polygon'] },
                 { kind: 'transaction', reference: '<img src=x>', networks: ['bitcoin'] }] }]);
  element('ciText').value = `${ETH} is sanctioned`;
  await context.previewIntake();
  const html = element('ciCandidates').innerHTML;
  assert.match(html, /data-ci="0" checked/);
  assert.match(html, /<option value="polygon">polygon<\/option>/);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /&lt;not&gt; a finding/);
});

test('create sends only checked selections with the chosen network and opens the case', async () => {
  const { context, element, calls, opened } = workspace([
    { truncated: false, note: 'n', candidates: [{ kind: 'wallet', reference: ETH, networks: ['ethereum', 'polygon'] },
                                                 { kind: 'transaction', reference: '0x' + 'ab'.repeat(32), networks: ['ethereum'] }] },
    { case: { id: 'AML-1' }, links: [{}] }]);
  element('ciText').value = 'text';
  await context.previewIntake();
  element('ciTitle').value = 'Victim report';
  element('ciPriority').value = 'high';
  const root = { querySelector: selector => ({
    '[data-ci="0"]': { checked: true }, '[data-ci-net="0"]': { value: 'polygon' },
    '[data-ci="1"]': { checked: false }, '[data-ci-net="1"]': { value: 'ethereum' } }[selector]) };
  element('ciCandidates').querySelector = root.querySelector;
  await context.createIntakeCase();
  assert.deepEqual(calls[1], ['/api/v1/case-intake/case', { title: 'Victim report', text: 'text', priority: 'high',
    selections: [{ kind: 'wallet', network: 'polygon', reference: ETH }] }]);
  assert.deepEqual(opened, ['AML-1']);
  assert.match(element('ciMessage').innerHTML, /Created AML-1 with 1 linked/);
});

test('missing text or title is refused locally and server errors are escaped', async () => {
  const { context, element, calls } = workspace([new Error('<b>denied</b>')]);
  await context.previewIntake();
  assert.equal(calls.length, 0);
  assert.match(element('ciMessage').innerHTML, /Paste some text first/);
  element('ciTitle').value = 'ab';
  element('ciCandidates').querySelector = () => null;
  await context.createIntakeCase();
  assert.match(element('ciMessage').innerHTML, /3\+ characters/);
  element('ciTitle').value = 'Valid title';
  await context.createIntakeCase();
  assert.match(element('ciMessage').innerHTML, /&lt;b&gt;denied/);
});
