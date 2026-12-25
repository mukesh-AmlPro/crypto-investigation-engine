// S12.20 and S13.11.01: what the speed check and the benchmark count as a failure, without a browser.
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path');
const root = path.join(__dirname, '..', '..'), read = f => fs.readFileSync(path.join(root, f), 'utf8');
const {BUDGETS, over, room, middle, WORK_MS} = require('../../backend/scripts/browser_vitals.cjs'), bench = require('../../backend/scripts/browser_productivity.cjs');

test('a value over its budget, or not measured at all, is a failure', () => {
  assert.deepEqual(over('home', {FCP: 1800, LCP: 2500, CLS: 0.1}), []);
  assert.deepEqual(over('home', {FCP: 1801, LCP: 10, CLS: 0}), ['home: FCP is 1801, the budget is 1800']);
  assert.match(over('home', {FCP: 1, CLS: 0})[0], /LCP is not measured/);
});
test('a slower computer gives time more room, up to four times, and never lets the page jump more', () => {
  assert.equal(room(WORK_MS / 2), 1); assert.equal(room(WORK_MS * 2), 2); assert.equal(room(WORK_MS * 50), 4);
  assert.deepEqual(over('home', {FCP: 3600, LCP: 5000, CLS: 0.1}, 2), []); assert.equal(over('home', {FCP: 1, LCP: 1, CLS: 0.11}, 4).length, 1);
});
test('the budgets cover the pages of the task and are not looser than the public limits for a good page', () => {
  assert.deepEqual(Object.keys(BUDGETS), ['home', 'login', 'overview', 'cases', 'wallet', 'trace']);
  const good = {FCP: 1800, LCP: 2500, CLS: 0.1, INP: 200};
  for (const [name, b] of Object.entries(BUDGETS)) for (const [k, max] of Object.entries(b)) if (good[k]) assert.ok(max <= good[k], `${name} ${k}`);
  const doc = read('docs/PERFORMANCE_BUDGETS.md'); for (const name of Object.keys(BUDGETS)) assert.match(doc, new RegExp(`^\\| ${name}`, 'mi'), name);
  assert.equal(middle([5, null, 1, 3]), 3); assert.equal(middle([null]), null);
});
test('the benchmark fails on more clicks or fields and never on time', () => {
  const before = {a: {clicks: 2, fields: 1, wait_seconds: 1, screens_scrolled: 0}};
  assert.deepEqual(bench.worse(before, {a: {clicks: 2, fields: 1, wait_seconds: 9, screens_scrolled: 5}}), []);
  assert.deepEqual(bench.worse(before, {a: {clicks: 3, fields: 1}, fresh: {clicks: 9, fields: 9}}), ['a: 3 clicks, before 2']);
});
test('the stored benchmark names its commit and says that no people took part', () => {
  const d = JSON.parse(read('docs/benchmarks/productivity.json'));
  assert.match(d.what, /No people took part/); assert.match(d.commit, /^[0-9a-f]{10}$/); assert.ok(d.runs >= 5); assert.equal(Object.keys(d.tasks).length, 4);
  assert.match(read('docs/benchmarks/README.md'), /not a study with people/);
});
test('the first picture is the right one, and the workspace is shown when it is put together', () => {
  const html = read('frontend/index.html'), app = read('frontend/app.js'), early = read('frontend/early.js');
  assert.ok(html.indexOf('<script src="early.js"></script>') < html.indexOf('id="authScreen"')); assert.doesNotMatch(early, /fetch|innerHTML|XMLHttpRequest/);
  assert.ok(app.indexOf('await pageAssembled') < app.indexOf("$('appShell').classList.remove('hidden')") && app.indexOf('await pageAssembled') > 0);
  assert.equal((app.match(/classList\.remove\('opening'\)/g) || []).length, 2);
  assert.match(read('frontend/dashboards.js'), /signed out: the next person never sees these figures/);
});
