'use strict';
// S6.19.04: opt-in monitoring from a screening result is a real action that adds a watch.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/screening.js'), 'utf8');
const start = src.indexOf('  function monitorButton(');
const end = src.indexOf('  async function startMonitoring(');
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const monitorButton = new Function('e', src.slice(start, end) + '; return monitorButton;')(escapeHtml);

test('each screening result offers monitoring with escaped data attributes', () => {
  const html = monitorButton('ethereum', '0xabc"><x');
  assert.match(html, /data-sc-watch="0xabc&quot;&gt;&lt;x" data-sc-net="ethereum">Monitor this wallet<\/button>/);
  assert.match(html, /Adds it to your watchlist/);
});

test('the button posts a normal watch and handles an existing one', () => {
  assert.match(src, /api\('\/api\/v1\/workspace\/watchlist', \{method: 'POST', body: JSON\.stringify\(\{network: button\.dataset\.scNet, address: button\.dataset\.scWatch, kind: 'watch'\}\)\}\)/);
  assert.match(src, /err\.status === 409 \? 'Already monitored'/);
  assert.match(src, /\$\('scResult'\)\.addEventListener\('click', ev => \{ const b = ev\.target\.closest\('\[data-sc-watch\]'\); if \(b\) startMonitoring\(b\); \}\)/);
  assert.match(src, /\+ monitorButton\(net, r\.address\) \+/);
});
