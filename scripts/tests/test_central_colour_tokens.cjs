'use strict';
// S12.18.04: Central Intelligence colours live in one token block per theme, not in individual rules.
const test = require('node:test'); const assert = require('node:assert');
const fs = require('node:fs'); const path = require('node:path');
const dir = path.join(__dirname, '..', '..', 'frontend'); const read = n => fs.readFileSync(path.join(dir, n), 'utf8');
const strip = s => s.replace(/\/\*[\s\S]*?\*\//g, '');
const central = strip(read('central.css')); const light = strip(read('light.css'));
const COLOUR = /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/;
const block = (css, selector) => { const m = css.match(new RegExp('(?:^|[}\\s])' + selector.replace(/[.]/g, '\\.') + '\\{([^}]*--ci-[^}]*)\\}')); assert.ok(m, selector); return m[1]; };
const decls = body => Object.fromEntries([...body.matchAll(/(--ci-[a-z0-9-]+):([^;}]+)/g)].map(m => [m[1], m[2].trim()]));
const dark = decls(block(central, '.ci')); const lightTokens = decls(block(light, 'body.light .ci'));

test('central rules use tokens, not single-use colours', () => {
  const rules = central.replace(/(^|\})\s*\.ci\{[^}]*\}/, '$1');
  const offenders = rules.split('}').filter(r => COLOUR.test(r));
  assert.deepStrictEqual(offenders, []);
  const used = new Set([...rules.matchAll(/var\((--ci-[a-z0-9-]+)/g)].map(m => m[1]));
  for (const t of used) assert.ok(t in dark, `${t} defined for the dark theme`);
  for (const t of Object.keys(dark)) assert.ok(used.has(t), `${t} is used`);
});

test('light theme overrides central tokens instead of restyling each rule', () => {
  const rules = light.split('}').filter(r => /\.ci-/.test(r));
  assert.deepStrictEqual(rules, [], 'no per-rule Central Intelligence overrides remain in light.css');
  for (const t of Object.keys(lightTokens)) assert.ok(t in dark, `${t} exists in the dark theme`);
});

test('token values keep the previous palette in both themes', () => {
  assert.deepStrictEqual(dark, {
    '--ci-gold': '#e8b75a', '--ci-gold-2': '#f5d08a', '--ci-panel': '#141110', '--ci-panel-2': '#1b1714', '--ci-line': '#3a2f22', '--ci-mute': '#a99d8a',
    '--ci-gold-deep': '#8a6420', '--ci-track': '#2a231b', '--ci-ok': '#9fd69f', '--ci-ok-line': '#3d6b3d', '--ci-warn-line': '#7a5a1c', '--ci-bad': '#f1a1a1',
    '--ci-bad-line': '#7a2b2b', '--ci-official': '#c0392b', '--ci-unverified': '#8a7a5a', '--ci-research': '#4a6b8a'});
  assert.deepStrictEqual(lightTokens, {
    '--ci-gold': '#c2410c', '--ci-gold-2': '#9a3412', '--ci-panel': '#ffffff', '--ci-panel-2': '#ffffff', '--ci-line': '#e4e7ec', '--ci-mute': '#5d6779',
    '--ci-gold-deep': '#f0a45d', '--ci-track': '#f2f4f7', '--ci-ok': '#056440', '--ci-bad': '#a4182f'});
});

test('status pills outrank the light theme generic .bad colour', () => {
  // body.light .bad is (0,2,1); the pill rules must be at least (0,3,0) so the pill keeps its own token.
  for (const s of ['ok', 'warn', 'bad']) assert.match(central, new RegExp(`\\.ci \\.ci-pill\\.${s}\\{`));
});

test('pill text stays readable in both themes', () => {
  const lum = h => { const c = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
  for (const t of ['--ci-ok', '--ci-bad', '--ci-gold-2']) {
    assert.ok(ratio(dark[t], dark['--ci-panel']) >= 4.5, `${t} dark ${ratio(dark[t], dark['--ci-panel']).toFixed(2)}`);
    assert.ok(ratio(lightTokens[t], '#ffffff') >= 4.5, `${t} light ${ratio(lightTokens[t], '#ffffff').toFixed(2)}`);
  }
});
