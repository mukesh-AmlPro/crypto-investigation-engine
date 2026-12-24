'use strict';
// S12.20.05: people who ask their system for reduced motion get no smooth scrolling, sliding drawers or transitions.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const FRONTEND = path.join(__dirname, '../../frontend');
const read = name => fs.readFileSync(path.join(FRONTEND, name), 'utf8');
const own = (ext) => fs.readdirSync(FRONTEND).filter(f => f.endsWith(ext) && !f.includes('.bundle.'));

function load(matchMedia) {
  const window = {};
  vm.runInNewContext(read('motion.js'), matchMedia === undefined ? {window} : {window, matchMedia});
  return window;
}

test('scroll behaviour follows the reduced-motion setting', () => {
  const queries = [];
  const reduce = load(q => { queries.push(q); return {matches: true}; });
  assert.equal(reduce.amlproScrollBehavior(), 'auto');
  assert.equal(reduce.amlproReducedMotion(), true);
  assert.deepEqual(queries, ['(prefers-reduced-motion: reduce)', '(prefers-reduced-motion: reduce)']);
  const normal = load(() => ({matches: false}));
  assert.equal(normal.amlproScrollBehavior(), 'smooth');
  assert.equal(normal.amlproReducedMotion(), false);
});

test('without matchMedia, or when it throws, scrolling jumps instead of animating', () => {
  assert.equal(load(undefined).amlproScrollBehavior(), 'auto');
  assert.equal(load(() => { throw new Error('blocked'); }).amlproScrollBehavior(), 'auto');
});

test('no page script hard-codes smooth scrolling', () => {
  const offenders = own('.js').filter(f => f !== 'motion.js' && /behavior\s*:\s*["'`]smooth/.test(read(f)));
  assert.deepEqual(offenders, []);
});

test('every page script that asks for the scroll behaviour is loaded after motion.js', () => {
  const html = read('index.html');
  const order = [...html.matchAll(/<script src="([^"]+)"/g)].map(m => m[1]);
  const at = order.indexOf('motion.js');
  assert.ok(at >= 0, 'index.html loads motion.js');
  for (const f of own('.js').filter(f => f !== 'motion.js' && read(f).includes('amlproScrollBehavior'))) {
    const i = order.indexOf(f);
    assert.ok(i > at, `${f} is loaded after motion.js`);
  }
});

test('every stylesheet with motion has a reduced-motion rule placed after it', () => {
  for (const f of own('.css')) {
    const css = read(f).replace(/\/\*[\s\S]*?\*\//g, '');
    const motion = /(?:^|[;{\s])(?:transition|animation)\s*:|scroll-behavior\s*:\s*smooth/m;
    if (!motion.test(css)) continue;
    const guard = css.search(/prefers-reduced-motion\s*:\s*(?:reduce|no-preference)/);
    assert.ok(guard >= 0, `${f} has motion but no prefers-reduced-motion rule`);
    const smooth = css.search(/scroll-behavior\s*:\s*smooth/);
    if (smooth >= 0) {
      const after = css.slice(smooth).search(/prefers-reduced-motion\s*:\s*reduce[^{]*\{[^@]*scroll-behavior\s*:\s*auto/);
      assert.ok(after > 0, `${f}: smooth scrolling is switched off by a later reduced-motion rule`);
    }
  }
});

test('the public pages and the product demo switch transitions off', () => {
  assert.match(read('home.css'), /@media\(prefers-reduced-motion:reduce\)\{html\{scroll-behavior:auto\}[^}]*transition:none!important/);
  const demo = read('ffdemo.css');
  assert.match(demo, /prefers-reduced-motion:reduce\)\{[^}]*\.ff-drawer\{transition:none!important\}/);
});
