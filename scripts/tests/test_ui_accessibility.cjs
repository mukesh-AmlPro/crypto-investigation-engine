'use strict';
const assert = require('node:assert'); const fs = require('node:fs'); const path = require('node:path');
const dir = path.join(__dirname, '..', '..', 'frontend'); const read = n => fs.readFileSync(path.join(dir, n), 'utf8');
const html = read('index.html');

// Every choice list on the dashboard has a name a screen reader can say.
const named = tag => { const id = (tag.match(/\bid="([^"]+)"/) || [])[1]; const at = html.indexOf(tag); const before = html.slice(Math.max(0, at - 250), at);
  return /aria-label/.test(tag) || (id && html.includes(`for="${id}"`)) || before.lastIndexOf('<label') > before.lastIndexOf('</label'); };
const selects = html.match(/<select\b[^>]*>/g); assert.ok(selects.length > 30);
assert.deepStrictEqual(selects.filter(t => !named(t)), []);
assert.match(html, /<script src="a11y\.js" defer><\/script>/);
assert.match(read('intel.js'), /<th scope="col">/);

// A box that overflows and has nothing focusable becomes a named tab stop, and loses it once it fits again.
require(path.join(dir, 'a11y.js')); const {mark} = globalThis.a11yUx;
global.getComputedStyle = b => b.css;
const box = (o) => { const a = {}; return Object.assign({attrs: a, dataset: {}, css: {overflowX: 'auto', overflowY: 'visible'}, scrollWidth: 900, clientWidth: 300, scrollHeight: 50, clientHeight: 50, inner: null, id: '', parentElement: null, previousElementSibling: null,
  querySelector() { return this.inner; }, hasAttribute(n) { return n === 'tabindex' ? 'tabIndex' in this : n === 'data-scroll-stop' ? 'scrollStop' in this.dataset : n in a; }, setAttribute(n, v) { a[n] = v; },
  removeAttribute(n) { if (n === 'tabindex') delete this.tabIndex; else if (n === 'data-scroll-stop') delete this.dataset.scrollStop; else delete a[n]; }}, o); };
const wide = box({previousElementSibling: {matches: () => true, textContent: 'Record counts', previousElementSibling: null}}), fits = box({scrollWidth: 300}), withLink = box({inner: {}}),
  tall = box({scrollWidth: 300, scrollHeight: 900, css: {overflowX: 'auto', overflowY: 'auto'}}), hidden = box({css: {overflowX: 'hidden', overflowY: 'hidden'}});
const root = {querySelectorAll: () => [wide, fits, withLink, tall, hidden]};
mark(root); mark(root);
assert.deepStrictEqual([wide.tabIndex, wide.attrs.role, wide.attrs['aria-label']], [0, 'region', 'Record counts, scrollable']);
assert.strictEqual(tall.tabIndex, 0);
for (const b of [fits, withLink, hidden]) assert.ok(!('tabIndex' in b));
wide.scrollWidth = 300; mark(root);
assert.ok(!('tabIndex' in wide) && !('role' in wide.attrs) && !('aria-label' in wide.attrs));

// Text colours of the public website theme reach 4.5:1 on their own background.
const lum = h => { const c = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const css = read('site.css') + read('home.css');
for (const [fg, bg] of [['#f4f6fa', '#0b0f15'], ['#b3bdcc', '#161c25'], ['#9aa6b8', '#0b0f15'], ['#a9b4c4', '#161c25'], ['#8794a7', '#10151d'], ['#e3be78', '#161c25'],
  ['#14100a', '#d0a14c'], ['#14100a', '#d9ad5b'], ['#7fdcb0', '#12281f'], ['#ecc271', '#2a2112'], ['#f7a3ac', '#2d161b'], ['#6fcbd9', '#161c25'], ['#b3bdcc', '#1c2430']]) {
  for (const c of [fg, bg]) assert.ok(css.includes(c), c);
  assert.ok(ratio(fg, bg) >= 4.5, `${fg} on ${bg}: ${ratio(fg, bg).toFixed(2)}`);
}
// Central Intelligence has its own light surfaces, so its text is not dark on black there.
const light = read('light.css'); assert.match(light, /body\.light \.ci\{[^}]*--ci-panel:#ffffff/); assert.ok(ratio('#5d6779', '#ffffff') >= 4.5 && ratio('#9a3412', '#ffffff') >= 4.5);
console.log('ui accessibility ok');
