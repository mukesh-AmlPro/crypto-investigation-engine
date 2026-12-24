'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const {runInNewContext} = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const match = source.match(/function pathConfidenceHtml\(c, rule\) \{[\s\S]*?\n\}/);
const render = runInNewContext(match[0] + '; pathConfidenceHtml', {esc, short: v => v});

test('path confidence shows the level, each step and the rule, and escapes all of it', () => {
  const bad = '<img src=x onerror=alert(1)>';
  const html = render({level: 'Low', hops: [{from: bad, to: 'B', level: 'Low', reasons: [bad]}]}, 'Weakest link.' + bad);
  assert.match(html, /^<details style="max-width:16rem"><summary class="hint">Path confidence: <b>Low<\/b><\/summary>/);
  assert.match(html, /1\. &lt;img[^:]*→ B: <b>Low<\/b>/);
  assert.match(html, /Weakest link\./);
  assert.ok(!html.includes('<img'));
});

test('nothing is shown for a saved trace without confidence, and both path places use it', () => {
  assert.equal(render(undefined, ''), '');
  assert.match(source, /pathConfidenceHtml\(x\.confidence, t\.path_confidence_rule\)/);
  assert.match(source, /pathConfidenceHtml\(t\.target_confidence, t\.path_confidence_rule\)/);
});
