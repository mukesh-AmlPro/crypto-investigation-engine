'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../frontend/alertchannels.js'), 'utf8');
const settle = () => new Promise(r => setImmediate(r));

function fixture(channels) {
  const nodes = {};
  const node = id => (nodes[id] ||= {
    id, value: '', innerHTML: '', textContent: '', placeholder: '', listeners: {},
    classList: {set: new Set(['hidden']), toggle(c, on) { on ? this.set.add(c) : this.set.delete(c); },
      add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, contains(c) { return this.set.has(c); }},
    addEventListener(t, f) { this.listeners[t] = f; }
  });
  const calls = [], notes = [];
  let ready;
  const win = {};
  vm.runInNewContext(script, {
    window: win, escapeHtml: s => String(s ?? '').replace(/</g, '&lt;'), encodeURIComponent, JSON,
    notify: (m, k) => notes.push([m, k]),
    document: {getElementById: node, addEventListener: (_, f) => { ready = f; }},
    api: async (url, opts) => {
      calls.push([url, opts && opts.method, opts && opts.body ? JSON.parse(opts.body) : null]);
      if (!opts) return {channels};
      if (opts.method === 'POST' && url.endsWith('/channels')) return {id: 'n', signing_secret: opts.body.includes('webhook') ? 'SECRET123' : undefined};
      if (url.endsWith('/test')) return {ok: false, status: 'error: HTTP 404'};
      return {};
    }
  });
  node('acKind').value = 'slack';
  ready();
  return {nodes, node, calls, notes, win};
}

test('telegram shows the chat field and help text', () => {
  const f = fixture([]);
  f.node('acKind').value = 'telegram';
  f.node('acKind').listeners.change();
  assert.equal(f.node('acChat').classList.contains('hidden'), false);
  assert.match(f.node('acHelp').textContent, /BotFather/);
  f.node('acKind').value = 'slack';
  f.node('acKind').listeners.change();
  assert.equal(f.node('acChat').classList.contains('hidden'), true);
});

test('list shows hint only and escapes labels', async () => {
  const f = fixture([{id: 'c1', kind: 'slack', label: '<x>', hint: 'hooks.slack.com/…abcd', min_severity: 'high', enabled: true, last_status: 'ok'}]);
  await f.win.loadAlertChannels();
  const html = f.node('acList').innerHTML;
  assert.match(html, /hooks\.slack\.com\/…abcd/);
  assert.match(html, /&lt;x>/);
  assert.match(html, /Delivered/);
});

test('adding a webhook shows the signing secret once and clears the target', async () => {
  const f = fixture([]);
  f.node('acKind').value = 'webhook';
  f.node('acTarget').value = 'https://example.com/hook';
  await f.node('acForm').listeners.submit({preventDefault() {}});
  const post = f.calls.find(c => c[1] === 'POST');
  assert.deepEqual(post[2], {kind: 'webhook', label: '', target: 'https://example.com/hook', min_severity: ''});
  assert.equal(f.node('acTarget').value, '');
  assert.match(f.node('acSecret').innerHTML, /SECRET123/);
});

test('delete needs a second click and test failures are reported', async () => {
  const f = fixture([{id: 'c1', kind: 'discord', label: 'D', hint: 'h', min_severity: 'low', enabled: true}]);
  const click = async (ac) => { await f.node('acList').listeners.click({target: {closest: () => ({dataset: {ac, id: 'c1', on: '1'}, textContent: ''})}}); await settle(); };
  await click('delete');
  assert.equal(f.calls.filter(c => c[1] === 'DELETE').length, 0);
  assert.match(f.node('acList').innerHTML, /Confirm delete/);
  await click('delete');
  assert.equal(f.calls.filter(c => c[1] === 'DELETE').length, 1);
  await click('test');
  assert.deepEqual(f.notes.at(-1), ['Test failed: error: HTTP 404', 'error']);
});
