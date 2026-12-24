'use strict';
// S12.18.04: Analytics page colours live in one token block per theme, not in individual rules.
const test = require('node:test'); const assert = require('node:assert');
const fs = require('node:fs'); const path = require('node:path');
const dir = path.join(__dirname, '..', '..', 'frontend'); const read = n => fs.readFileSync(path.join(dir, n), 'utf8');
const strip = s => s.replace(/\/\*[\s\S]*?\*\//g, '');
const analytics = strip(read('analytics.css')); const light = strip(read('light.css'));
const COLOUR = /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/;
const block = (css, selector) => { const m = css.match(new RegExp(selector.replace(/[.]/g, '\\.') + '\\{([^}]*--an-[^}]*)\\}')); assert.ok(m, selector); return m[1]; };
const decls = body => Object.fromEntries([...body.matchAll(/(--an-[a-z-]+):([^;}]+)/g)].map(m => [m[1], m[2].trim()]));
const dark = decls(block(analytics, ':root')); const lightTokens = decls(block(light, 'body.light'));

test('analytics rules use tokens, not single-use colours', () => {
  const rules = analytics.replace(/:root\{[^}]*\}/, '');
  const offenders = rules.split('}').filter(r => COLOUR.test(r));
  assert.deepStrictEqual(offenders, []);
  const used = new Set([...rules.matchAll(/var\((--an-[a-z-]+)/g)].map(m => m[1]));
  assert.ok(used.size >= 15, `${used.size} tokens used`);
  for (const t of used) assert.ok(t in dark, `${t} defined for the dark theme`);
  for (const t of Object.keys(dark)) assert.ok(used.has(t), `${t} is used`);
});

test('light theme overrides analytics tokens instead of restyling each rule', () => {
  const rules = light.split('}').filter(r => /\.an-/.test(r));
  assert.deepStrictEqual(rules, [], 'no per-rule analytics overrides remain in light.css');
  for (const t of Object.keys(lightTokens)) assert.ok(t in dark, `${t} exists in the dark theme`);
});

test('token values match the palette in both themes (light up trend darkened for contrast)', () => {
  assert.deepStrictEqual(dark, {
    '--an-up': '#4fe0b3', '--an-down': '#ff8096', '--an-text-fallback': '#9aa7b8', '--an-tile-bg': '#ffffff06', '--an-tile-line': '#ffffff14',
    '--an-mini-bg': '#ffffff06', '--an-mini-line': '#ffffff12', '--an-summary-bg': '#f2b5440d', '--an-summary-line': '#f2b54440', '--an-track': '#ffffff0d',
    '--an-axis': '#ffffff1a', '--an-seq': '#f2b544', '--an-seq-hover': '#ffd27a', '--an-crit': '#ff4d6a', '--an-serious': '#ff8a3d', '--an-warn': '#f2c14e',
    '--an-neutral': '#8a9bb5', '--an-muted': '#5b6677'});
  assert.deepStrictEqual(lightTokens, {
    '--an-up': '#067647', '--an-down': '#d92d20', '--an-tile-bg': '#fff', '--an-tile-line': '#eceef2', '--an-mini-bg': '#fff', '--an-mini-line': '#eceef2',
    '--an-summary-bg': 'var(--soft)', '--an-summary-line': 'var(--soft-line)', '--an-track': '#f2f4f7', '--an-axis': '#e4e7ec', '--an-seq': '#f79009', '--an-seq-hover': '#e8590c'});
  // Muted labels still resolve --muted on the element itself, so the light theme's darker muted text applies.
  assert.match(analytics, /\.an-tile span\{[^}]*color:var\(--muted,var\(--an-text-fallback\)\)/);
});

test('trend colours stay readable in both themes', () => {
  const lum = h => { const c = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
  for (const t of ['--an-up', '--an-down']) {
    assert.ok(ratio(dark[t], '#161c25') >= 4.5, `${t} dark ${ratio(dark[t], '#161c25').toFixed(2)}`);
    assert.ok(ratio(lightTokens[t], '#ffffff') >= 4.5, `${t} light ${ratio(lightTokens[t], '#ffffff').toFixed(2)}`);
  }
});
