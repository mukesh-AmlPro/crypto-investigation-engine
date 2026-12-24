'use strict';
// S12.18.03 Typography: guards for the shared type rules across the public site
// and the workspace. Reads the shipped CSS, inline <style> blocks and the CSS
// strings that scripts inject, so a regression is caught without a browser.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const FRONTEND = path.join(__dirname, '..', '..', 'frontend');
const MIN_TEXT_PX = 11;

// SVG <text> inside zoomable graphs is drawn in viewBox units, so its on-screen
// size follows the zoom level and the drawing, not the CSS pixel value. These
// rules are listed one by one; any other rule below the minimum fails.
const SVG_TEXT_RULES = new Set([
  'enterprise.css .xv-ax',
  'enterprise.css .xv-n',
  'flow.js .fce text',
  'flow.js .fcn .t2',
  'flow.js .fcn .sym',
  'index.html .gnode text',
  'intel.js .gnode text',
]);

const GENERIC = new Set(['sans-serif', 'serif', 'monospace', 'system-ui', 'ui-monospace',
  'ui-sans-serif', 'ui-serif', 'cursive', 'fantasy', 'inherit', 'initial', 'unset']);

function sources() {
  return fs.readdirSync(FRONTEND)
    .filter((f) => /\.(css|html|js)$/.test(f) && !/bundle|\.min\./.test(f))
    .map((f) => ({ name: f, text: fs.readFileSync(path.join(FRONTEND, f), 'utf8') }));
}

function selectorAt(text, index) {
  const open = text.lastIndexOf('{', index);
  const close = Math.max(text.lastIndexOf('}', open), text.lastIndexOf('\n', open), text.lastIndexOf('>', open));
  return text.slice(close + 1, open).trim();
}

const fontFaces = () => sources().flatMap(({ name, text }) =>
  [...text.matchAll(/@font-face\s*\{([^}]*)\}/g)].map((m) => ({ name, body: m[1] })));

test('fonts are self-hosted woff2 files with swap display and an OFL licence', () => {
  const faces = fontFaces();
  assert.ok(faces.length >= 4, 'expected the Inter, Space Grotesk and JetBrains Mono faces');
  const licences = fs.readdirSync(path.join(FRONTEND, 'vendor-licenses'));
  for (const { name, body } of faces) {
    const family = /font-family\s*:\s*"([^"]+)"/.exec(body)[1];
    const src = /src\s*:\s*url\(([^)]+)\)/.exec(body)[1];
    assert.match(src, /^\/dashboard\/fonts\/[a-z0-9-]+\.woff2$/, `${name}: ${family} must load from /dashboard/fonts`);
    assert.ok(fs.existsSync(path.join(FRONTEND, 'fonts', path.basename(src))), `${name}: missing ${src}`);
    assert.match(body, /font-display\s*:\s*swap/, `${name}: ${family} must not hide text while loading`);
    const slug = family.toLowerCase().replace(/\s+/g, '-');
    assert.ok(licences.includes(`${slug}-OFL.txt`), `${family} needs vendor-licenses/${slug}-OFL.txt`);
  }
  for (const file of fs.readdirSync(path.join(FRONTEND, 'fonts'))) {
    assert.ok(faces.some(({ body }) => body.includes(file)), `unused font file ${file}`);
  }
});

test('no page loads fonts from another site', () => {
  for (const { name, text } of sources()) {
    assert.doesNotMatch(text, /fonts\.(googleapis|gstatic)\.com|use\.typekit|fonts\.bunny/i, name);
    for (const m of text.matchAll(/@import\s+url\(([^)]+)\)/g)) {
      assert.doesNotMatch(m[1], /^['"]?https?:/, `${name}: external @import ${m[1]}`);
    }
  }
});

test(`interface text is at least ${MIN_TEXT_PX}px`, () => {
  const small = [];
  const pattern = /(font-size\s*:\s*|font\s*:\s*(?:[a-z0-9-]+\s+)*?)(\d+(?:\.\d+)?)px/g;
  for (const { name, text } of sources()) {
    for (const m of text.matchAll(pattern)) {
      const px = Number(m[2]);
      if (px >= MIN_TEXT_PX) continue;
      const rule = `${name} ${selectorAt(text, m.index)}`;
      if (!SVG_TEXT_RULES.has(rule)) small.push(`${rule} (${px}px)`);
    }
  }
  assert.deepStrictEqual(small, []);
});

test('the SVG exceptions still exist, so the list cannot hide new rules', () => {
  const all = sources();
  for (const rule of SVG_TEXT_RULES) {
    const [file, ...sel] = rule.split(' ');
    const text = all.find((s) => s.name === file).text;
    assert.ok(text.includes(`${sel.join(' ')}{`), `stale exception: ${rule}`);
  }
});

test('every font stack ends with a generic family', () => {
  const bad = [];
  for (const { name, text } of sources()) {
    const css = text.replace(/@font-face\s*\{[^}]*\}/g, '');
    for (const m of css.matchAll(/font-family\s*:\s*([^;}<]+)/g)) {
      const value = m[1].split(/"\s*[>\s/]|"$/)[0].replace(/!important/, '').trim();
      if (value.includes('var(')) continue;
      const last = value.split(',').pop().trim().replace(/^["']|["']$/g, '').toLowerCase();
      if (!GENERIC.has(last)) bad.push(`${name}: ${value}`);
    }
  }
  assert.deepStrictEqual(bad, []);
});

test('body text keeps a readable size and line height', () => {
  const read = (f) => fs.readFileSync(path.join(FRONTEND, f), 'utf8');
  for (const [file, minPx] of [['index.html', 14], ['home.css', 16]]) {
    const m = /body\{[^}]*font:(\d+)px\/([\d.]+)\s/.exec(read(file));
    assert.ok(m, `${file}: body font shorthand`);
    assert.ok(Number(m[1]) >= minPx, `${file}: body ${m[1]}px`);
    assert.ok(Number(m[2]) >= 1.4, `${file}: line-height ${m[2]}`);
  }
});

test('figures line up: tables, statistics and monospace values use tabular numerals', () => {
  const enterprise = fs.readFileSync(path.join(FRONTEND, 'enterprise.css'), 'utf8');
  assert.match(enterprise, /table\{font-variant-numeric:tabular-nums\}/);
  assert.match(enterprise, /\.statvalue\{[^}]*font-variant-numeric:tabular-nums/);
  assert.match(enterprise, /\.ds-kpi-value\{[^}]*font-variant-numeric:tabular-nums/);
  const ffdemo = fs.readFileSync(path.join(FRONTEND, 'ffdemo.css'), 'utf8');
  assert.match(ffdemo, /\.mono\{[^}]*font-variant-numeric:tabular-nums/);
});
