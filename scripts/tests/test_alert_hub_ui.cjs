'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../frontend/monitoring.js'), 'utf8');
const settle = () => new Promise(r => setImmediate(r));

function fixture() {
  const nodes = new Map(), calls = [], notes = [];
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {value: '', innerHTML: '', listeners: {},
      classList: {set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, contains(c) { return this.set.has(c); }},
      addEventListener(type, cb) { this.listeners[type] = cb; }});
    return nodes.get(id);
  };
  const commentBox = {innerHTML: '', classList: node('__box').classList};
  commentBox.classList.add('hidden');
  let onPage;
  vm.runInNewContext(script, {
    $: node, escapeHtml: s => String(s ?? '').replace(/</g, '&lt;'), fmtTime: String, addrLink: String, txLink: String,
    table: (_, rows) => rows.flat().join(' '), URLSearchParams, location: {hash: '#watchlist'}, CSS: {escape: String},
    signedInUser: {email: 'me@example.test', role: 'investigator'}, openCase() {}, notify: (m, k) => notes.push([m, k]),
    api: async (url, opts) => {
      calls.push([url, opts && opts.method, opts && opts.body]);
      if (url.includes('/assignees')) return {items: [{email: 'me@example.test', self: true}]};
      if (url.includes('/comments')) return {items: opts ? [{author: 'me@example.test', created_at: 't', body: JSON.parse(opts.body).body}] : []};
      if (url.includes('/alerts?')) return {items: [{id: 'a1', title: 'T', status: 'open', severity: 'high', assignee_email: 'other@example.test', comment_count: 2}]};
      return {};
    },
    document: {addEventListener(_, cb) { cb(); }, querySelector: sel => (sel.startsWith('[data-alc=') ? commentBox : null)},
    window: {addEventListener(_, cb) { onPage = cb; }}, setInterval() {}
  });
  return {node, calls, notes, onPage: () => onPage(), commentBox};
}

test('filters are sent and the owner column offers assignees', async () => {
  const f = fixture();
  f.node('alStatus').value = 'open'; f.node('alSeverity').value = 'high'; f.node('alAssigned').value = 'me';
  f.onPage(); await settle();
  const list = f.calls.find(c => c[0].includes('/alerts?'))[0];
  assert.match(list, /status=open/); assert.match(list, /severity=high/); assert.match(list, /assigned=me/);
  const html = f.node('alTable').innerHTML;
  assert.match(html, /data-assign="a1"/);
  assert.match(html, /<option value="other@example.test" selected>/);
  assert.match(html, /Me \(me@example.test\)/);
  assert.match(html, /Comments \(2\)/);
  assert.doesNotMatch(html, /data-act="assign"/);
});

test('changing the owner patches the alert without a browser prompt', async () => {
  const f = fixture();
  f.onPage(); await settle();
  f.node('alTable').listeners.change({target: {closest: () => ({dataset: {assign: 'a1'}, value: 'me@example.test'})}});
  await settle();
  const patch = f.calls.find(c => c[1] === 'PATCH');
  assert.deepEqual([patch[0], JSON.parse(patch[2])], ['/api/v1/monitoring/alerts/a1', {assigned_to: 'me@example.test'}]);
  assert.equal(f.notes.at(-1)[1], 'success');
});

test('comments open, escape text and post new comments', async () => {
  const f = fixture();
  f.onPage(); await settle();
  await f.node('alTable').listeners.click({target: {closest: sel => (sel === '[data-al]' ? {dataset: {al: 'a1', act: 'comments'}} : null)}});
  await settle();
  assert.equal(f.commentBox.classList.contains('hidden'), false);
  assert.match(f.commentBox.innerHTML, /No comments yet/);
  const form = {dataset: {alcForm: 'a1'}, elements: {body: {value: '<script>x'}}, parentElement: f.commentBox};
  f.node('alTable').listeners.submit({preventDefault() {}, target: {closest: () => form}});
  await settle();
  assert.match(f.commentBox.innerHTML, /&lt;script>x/);
  assert.ok(f.calls.some(c => c[1] === 'POST' && c[0].endsWith('/alerts/a1/comments')));
});
