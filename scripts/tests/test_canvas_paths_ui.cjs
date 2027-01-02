'use strict';
// S3.7: the list of routes on the canvas: every route within the limits, no endless loop, and a word when a limit ended the search.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../../frontend/flowpro.js'), 'utf8');
const code = source.slice(source.indexOf('function fcPathType('), source.indexOf('function fcRankPaths('));

function load(rows) {
  const edges = new Map();
  for (const [from, to, day] of rows) {
    const key = from + '>' + to, e = edges.get(key) || edges.set(key, {key, from, to, txs: []}).get(key);
    e.txs.push({timestamp: day ? `2026-01-${String(day).padStart(2, '0')}T00:00:00Z` : null});
  }
  const names = new Set(rows.flatMap(r => [r[0], r[1]]));
  const ctx = {FCP_VERIFIED: new Set(['OFFICIAL']), FC: {nodes: new Map([...names].map(n => [n, {id: n, labels: []}]))}, fcEdges: () => edges};
  vm.runInNewContext(code + '\nthis.find = fcFindPaths;', ctx);
  return ctx.find;
}
const route = p => p.steps[0].from + p.steps.map(s => s.to).join('');

test('a graph with branches and a loop gives every route, and ends', () => {
  const find = load([['A', 'B', 1], ['B', 'D', 2], ['A', 'C', 1], ['C', 'D', 2], ['B', 'A', 3], ['C', 'B', 2], ['B', 'C', 2]]);
  const found = find('A', 'D', 6);
  assert.deepEqual([...new Set(found.map(route))].sort(), ['ABCD', 'ABD', 'ACBD', 'ACD']);
  assert.equal(found.more, false);
  assert.deepEqual([...new Set(find('A', 'D', 2).map(route))].sort(), ['ABD', 'ACD']);
  assert.equal(find('A', 'D', 1).length, 0);
});

test('a directed route whose times cannot follow each other is named and comes last', () => {
  const found = load([['A', 'B', 10], ['B', 'D', 5], ['A', 'C', 1], ['C', 'D', 2]])('A', 'D', 3);
  assert.deepEqual([...found.map(route)], ['ACD', 'ABD']);
  assert.match(found[0].type, /directed flow/); assert.match(found[1].type, /^Impossible order/); assert.equal(found[1].directed, false);
  const two = load([['A', 'B', 10], ['A', 'B', 3], ['B', 'D', 5]])('A', 'D', 3);
  assert.equal(two[0].directed, true, 'the earlier of two payments fits');
  assert.equal(load([['A', 'B', null], ['B', 'D', 5]])('A', 'D', 3)[0].directed, true, 'an unknown time proves nothing');
});

test('a limit that ends the search is said', () => {
  const rows = []; for (let i = 0; i < 50; i++) rows.push(['A', 'm' + i, 1], ['m' + i, 'Z', 2]);
  const found = load(rows)('A', 'Z', 2);
  assert.equal(found.length, 40); assert.equal(found.more, true);
  assert.match(source, /More routes exist than are listed/);
});
