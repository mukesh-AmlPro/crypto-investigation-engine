'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;')};
ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/examples.js'), 'utf8'), ctx);
const {list, html} = ctx.incidentExamples;

test('every incident example is a real-looking public case with a source', () => {
  assert.ok(list.length >= 4);
  const hashes = new Set();
  for (const x of list) {
    assert.match(x.hash, /^0x[0-9a-f]{64}$/);
    assert.ok(!hashes.has(x.hash)); hashes.add(x.hash);
    assert.match(x.source, /^https:\/\//);
    assert.ok(Number.isInteger(x.block) && x.block > 0);
    assert.ok(x.what.length > 40 && x.learn.length > 10);
    assert.equal(x.network, 'ethereum');
  }
});

test('the card escapes text and links open safely', () => {
  const out = html();
  assert.equal((out.match(/data-example=/g) || []).length, list.length);
  assert.equal((out.match(/rel="noopener noreferrer"/g) || []).length, list.length);
  assert.match(out, /Learn from public incidents/);
});
