// S12.18.04: a colour that only one rule of a page stylesheet uses has a shared name; the same name is the same colour everywhere.
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path');
const dir = path.join(__dirname, '../../frontend'), read = f => fs.readFileSync(path.join(dir, f), 'utf8');
const FILES = ['enterprise', 'home', 'site', 'workspace', 'overview', 'ffdemo', 'login', 'hero3d', 'central', 'methodology', 'light'].map(f => f + '.css');
const COLOUR = /#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})\b|(?:rgb|hsl)a?\([^()]*\)/gi;
// values of declarations; selectors such as #add, custom properties, comments, strings and url() are left out
const values = css => css.replace(/\/\*[\s\S]*?\*\/|"[^"\n]*"|'[^'\n]*'|url\([^)]*\)/g, '').split(/([{;}])/).reduce((out, part, i, all) => { const m = i % 2 === 0 && all[i + 1] !== '{' && part.match(/^\s*([a-z-]+)\s*:([\s\S]*)$/i); if (m && !m[1].startsWith('--')) out.push(m[2]); return out; }, []);
const defined = css => [...css.matchAll(/(--tone-[a-z0-9-]+):([^;}]+)/g)].map(m => [m[1], m[2].trim()]);

test('no page stylesheet has a colour of its own that one rule uses', () => {
  for (const f of FILES) {
    const count = {};
    for (const v of values(read(f))) for (const [c] of v.matchAll(COLOUR)) count[c.toLowerCase()] = (count[c.toLowerCase()] || 0) + 1;
    assert.deepEqual(Object.keys(count).filter(c => count[c] === 1), [], `${f}: give the colour a --tone name, or use one that exists`);
  }
});

test('a tone has one value in all stylesheets, is defined where it is used, and no theme changes it', () => {
  const all = {};
  for (const f of fs.readdirSync(dir).filter(x => x.endsWith('.css'))) {
    const css = read(f), here = defined(css), names = new Set(here.map(x => x[0])), used = new Set([...css.matchAll(/var\((--tone-[a-z0-9-]+)\)/g)].map(m => m[1]));
    for (const [n, v] of here) { assert.equal(all[n] ?? v, v, `${n} in ${f}`); all[n] = v; }
    assert.equal(names.size, here.length, `${f} defines a tone twice`);
    assert.deepEqual([...used].sort(), [...names].sort(), f);
    if (here.length) assert.match(css, /:root\{--tone-/);
  }
  assert.equal(new Set(Object.values(all)).size, Object.keys(all).length, 'two names for one colour');
  assert.ok(Object.keys(all).length > 200);
});
