'use strict';
const test = require('node:test'); const assert = require('node:assert/strict'); const fs = require('node:fs'); const path = require('node:path');
const dir = path.join(__dirname, '../../frontend'); const read = n => fs.readFileSync(path.join(dir, n), 'utf8');
require('../../frontend/product-visuals.js');
const draw = globalThis.amlproProductVisual, rows = globalThis.amlproProductCase;

test('every product page has a labelled picture and an unknown page has none', () => {
  for (const key of ['trace', 'explorer', 'defi', 'monitor', 'risk', 'cases', 'ai', 'osint']) {
    const html = draw(key);
    assert.match(html, /Illustrative example · not live data/); assert.match(html, /<figcaption>.{20,}/);
    if (key !== 'ai') assert.match(html, /role="img" aria-label="[^"]{40,}"/);
    assert.doesNotMatch(html, /NaN|undefined/);
  }
  assert.equal(draw('nope'), '');
  const page = read('products.html'); assert.ok(page.indexOf('product-visuals.js') < page.indexOf('/dashboard/products.js'));
});

test('the case is the one used on the homepage and its amounts add up', () => {
  const demo = [...read('src/fundflow3d.js').matchAll(/label: '([\d.]+) ETH', time: '([\d:]+) UTC'/g)].map(m => [+m[1], m[2]]);
  assert.deepEqual(rows.map(r => [r[2], r[3]]), demo);
  const flow = {}; for (const [a, b, v] of rows) { flow[a] = (flow[a] || 0) - v; flow[b] = (flow[b] || 0) + v; }
  for (const n of ['Drainer', 'Peel chain', 'Bridge']) assert.ok(flow[n] >= -1e-9 && flow[n] < 0.05, n);
});

test('alerts follow the transfer at the next check, and the score is the sum of its factors', () => {
  const minutes = t => +t.slice(0, 2) * 60 + +t.slice(3), n = {};
  for (const r of rows) { const next = Math.ceil(minutes(r[3]) / 15) * 15; n[next] = (n[next] || 0) + 1; }
  assert.deepEqual(n, {855: 3, 885: 2, 915: 1}); assert.match(draw('monitor'), /3 at 14:15, 2 at 14:45 and 1 at 15:15/);
  const points = [...draw('risk').matchAll(/>\+(\d+)</g)].map(m => +m[1]);
  assert.equal(points.reduce((a, b) => a + b), 72); assert.match(draw('risk'), />72, High</);
  for (const f of ['home.html', 'src/fundflow3d.js', 'product-visuals.js']) assert.doesNotMatch(read(f), /No exchange deposit found/);
});

test('the five sample steps cite the actual unresolved and exchange transfers for review', () => {
  const html = read('home.html');
  const tabs = [...html.matchAll(/role="tab" data-view="(\w+)">([A-Za-z]+)</g)];
  assert.deepEqual(tabs.map(m => m[2]), ['Discover', 'Screen', 'Trace', 'Investigate', 'Report']);
  for (const [, view] of tabs) assert.ok(draw(view));
  assert.match(html, /id="expReview" hidden/);
  for (const number of [5, 6]) {
    const [from, to, amount, time] = rows[number - 1];
    assert.ok(html.includes(`Transfer ${number} · ${time} UTC · ${from} → ${to} · ${amount.toFixed(2)} ETH`));
  }
  assert.ok(html.includes('Reviewer check'));
});

test('sample report review follows click, keyboard wrap and Home selection', () => {
  const tabs = [...read('home.html').matchAll(/role="tab" data-view="(\w+)"/g)].map(([, view]) => ({
    dataset: {view}, setAttribute(k, v) { this[k] = String(v); },
    addEventListener(k, fn) { this[k] = fn; }, focus() {}, scrollIntoView() {}
  }));
  const ids = {experienceDemo: {querySelectorAll: () => tabs}, expPanel: {setAttribute() {}},
    expVisual: {}, expReview: {hidden: true}};
  require('node:vm').runInNewContext(read('home.js'), {
    document: {getElementById: id => ids[id]}, window: {amlproProductVisual: draw}
  });
  const press = (i, key) => tabs[i].keydown({key, preventDefault() {}});
  assert.equal(ids.expVisual.innerHTML, draw('explorer'));
  press(0, 'ArrowLeft');
  assert.equal(ids.expReview.hidden, false);
  assert.equal(ids.expVisual.innerHTML, draw('cases'));
  press(4, 'Home');
  assert.equal(ids.expReview.hidden, true);
  tabs[4].click();
  assert.equal(ids.expReview.hidden, false);
  tabs[2].click();
  assert.equal(ids.expReview.hidden, true);
  assert.equal(ids.expVisual.innerHTML, draw('trace'));
});
