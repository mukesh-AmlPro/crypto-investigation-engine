'use strict';
const test = require('node:test'); const assert = require('node:assert/strict'); const fs = require('node:fs'); const path = require('node:path');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const header = read('partials/header.html');

test('the shared header lists the eight products, the solutions, the resources and the company pages', () => {
  const menus = [...header.matchAll(/<details class="mega[^"]*"><summary>([^<]+)<\/summary>([\s\S]*?)<\/details>/g)].map(m => [m[1], [...m[2].matchAll(/href="([^"]+)"/g)].map(x => x[1])]);
  assert.deepEqual(menus.map(m => m[0]), ['Platform', 'Solutions', 'Resources', 'About']);
  assert.deepEqual(menus[0][1], ['trace', 'explorer', 'defi', 'monitor', 'risk', 'cases', 'ai', 'osint'].map(k => '/products/' + k));
  assert.equal(menus[1][1].length, 6);
  const solutions = read('solutions.html');
  for (const link of menus[1][1]) assert.ok(solutions.includes(`id="${link.split('#')[1]}"`), link);
  assert.match(header, /Request early access/); assert.match(header, /aria-expanded="false" aria-controls="mainNav" aria-label="Open menu"/);
  assert.match(read('about.html'), /id="mission"/);
});

test('the supported network table shows words, filters by name and escapes text', () => {
  require('../../frontend/coverage.js');
  const items = [{id: 'bitcoin', name: 'Bitcoin', symbol: 'BTC', products: {explorer: 'yes', trace: 'limited', defi: 'no'}}, {id: 'x', name: '<b>X</b>', symbol: 'X', products: {}}];
  const all = globalThis.coverageUi.table(items, '');
  assert.match(all, />Yes</); assert.match(all, />Limited</); assert.match(all, />No</); assert.doesNotMatch(all, /<b>X/); assert.match(all, /2 of 2 networks/);
  assert.match(globalThis.coverageUi.table(items, 'btc'), /1 of 2 networks/); assert.match(globalThis.coverageUi.table(items, 'zzz'), /No network matches/);
});

test('the sample investigation is a keyboard tab list', () => {
  const home = read('home.html'), js = read('home.js');
  assert.match(home, /role="tablist" aria-label="Sample investigation"/); assert.equal((home.match(/role="tab" data-view="/g) || []).length, 5);
  assert.match(js, /ArrowRight/); assert.match(js, /aria-selected/);
});
