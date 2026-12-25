'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const box = {document: {addEventListener() {}}, escapeHtml: String};
box.globalThis = box;
runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/canvasviews.js'), 'utf8'), box);
const same = (a, b) => assert.deepEqual(JSON.parse(JSON.stringify(a)), b);
test('a view keeps positions and is put back; later addresses are counted', () => {
  const v = box.canvasViewTake('A', {view: {k: 1}, filters: {asset: 'USDT'}, collapsed: ['x'], nodes: [{id: 'a', x: 1.234, y: 2}, {id: 'gone', x: 0, y: 0}]}, 'now');
  same(v.positions, {a: [1.2, 2], gone: [0, 0]});
  const nodes = new Map([['a', {x: 9, y: 9}], ['new', {x: 5, y: 5}], ['constructor', {x: 7, y: 7}]]);
  assert.equal(box.canvasViewPlace(v, nodes), 2);
  same([...nodes.values()], [{x: 1.2, y: 2}, {x: 5, y: 5}, {x: 7, y: 7}]);
});
test('damaged and excessive views of an imported file are dropped', () => {
  same(box.canvasViewsClean(undefined), []);
  const good = {name: ' N ', positions: {a: [1, 2], b: ['1', 2], c: null}, collapsed: ['a', 5], filters: 'x'};
  same(box.canvasViewsClean([null, {name: 'x'}, {name: '', positions: {}}, good]), [{name: 'N', saved_at: '', filters: {}, collapsed: ['a'], positions: {a: [1, 2]}}]);
  assert.equal(box.canvasViewsClean(Array(50).fill(good)).length, 12);
});
