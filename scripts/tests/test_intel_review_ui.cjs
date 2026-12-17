'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../frontend/intelreview.js'), 'utf8');
const settle = () => new Promise(resolve => setImmediate(resolve));

async function fixture(role, denied = false) {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {
      innerHTML: '', classList: {remove() {}}, scrollIntoView() {},
      insertAdjacentHTML(_, html) { this.innerHTML += html; },
      addEventListener(type, callback) { this[type] = callback; }
    });
    return nodes.get(id);
  };
  const posts = [], notifications = [];
  let status = 'approved';
  vm.runInNewContext(script, {
    $: node, signedInUser: {role}, escapeHtml: String, fmtTime: String,
    table: (_, rows) => JSON.stringify(rows), window: {addEventListener() {}},
    document: {addEventListener(_, callback) { callback(); }, querySelector: () => null}, setInterval() {},
    notify: (message, kind) => notifications.push([message, kind]),
    api: async (url, options) => {
      if (options) {
        posts.push([url, JSON.parse(options.body)]);
        if (denied) throw new Error('Review denied');
        status = 'rejected';
      }
      return {record: {active: 1, label: 'Fixture', review_status: status},
        history: [{action: status, comment: status === 'rejected' ? 'Source correction' : 'Reviewed'}]};
    }
  });
  node('lbTable').click({target: {closest: () => ({dataset: {lbhist: 'label/1'}})}});
  await settle();
  const panel = node('lbHistory');
  const reason = {value: '', focus() {}}, button = {disabled: false};
  return {panel, posts, notifications, reason, button, async submit(value) {
    reason.value = value;
    panel.submit({preventDefault() {}, target: {
      matches: () => true, elements: {namedItem: () => reason},
      querySelector: () => button, dataset: {withdrawLabel: 'label/1'}
    }});
    await settle();
  }};
}

test('Super Admin withdrawal requires a reason and refreshes history', async () => {
  const ui = await fixture('super_admin');
  assert.match(ui.panel.innerHTML, /Withdraw label/);
  await ui.submit('  ');
  assert.equal(ui.posts.length, 0);
  await ui.submit(' Source correction ');
  assert.deepEqual(ui.posts, [['/api/v1/labels/records/label%2F1/review', {decision: 'reject', comment: 'Source correction'}]]);
  assert.match(ui.panel.innerHTML, /rejected.*Source correction/);
  assert.doesNotMatch(ui.panel.innerHTML, /Withdraw label/);
});

test('Investigator cannot render or submit a withdrawal', async () => {
  const ui = await fixture('investigator');
  assert.doesNotMatch(ui.panel.innerHTML, /Withdraw label/);
  await ui.submit('Source correction');
  assert.equal(ui.posts.length, 0);
});

test('Denied withdrawal preserves history and enables retry', async () => {
  const ui = await fixture('super_admin', true);
  await ui.submit('Source correction');
  assert.match(ui.panel.innerHTML, /approved/);
  assert.equal(ui.button.disabled, false);
  assert.deepEqual(ui.notifications, [['Review denied', 'error']]);
});
