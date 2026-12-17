'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const capabilities = require('../../frontend/network-capabilities.js');

test('matrix separates declared adapter features from observed source checks', () => {
  const rows = capabilities.rows({
    capabilities: ['validate', 'balance', 'history', 'transaction'],
    health: {checks: {balance: 'ok', history: 'partial: sampled history'}}
  });
  assert.equal(rows.find(row => row.key === 'balance').declared, true);
  assert.equal(rows.find(row => row.key === 'balance').liveStatus, 'Passed at latest live source check');
  assert.equal(rows.find(row => row.key === 'history').liveStatus, 'partial: sampled history');
  assert.equal(rows.find(row => row.key === 'trace').declared, false);
  assert.equal(rows.find(row => row.key === 'trace').liveStatus, 'Not checked');
});

test('missing capability and health metadata is reported as unknown, not unsupported', () => {
  const rows = capabilities.rows({});
  assert.ok(rows.every(row => row.declared === false && row.liveStatus === 'Not checked'));
  assert.match(capabilities.matrixHtml({}), /does not prove a capability is unsupported/);
});

test('capability summaries stay plain text and matrices never inject unknown metadata', () => {
  assert.equal(capabilities.cardSummary({capabilities: ['validate', '<img src=x onerror=1>']}),
    'Address validation · <img src=x onerror=1>');
  const html = capabilities.matrixHtml({capabilities: ['<script>alert(1)</script>']});
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /script/);
});

test('public cards and investigator network centre both use the shared matrix helper', () => {
  const home = fs.readFileSync(path.join(__dirname, '../../frontend/home.js'), 'utf8');
  const intel = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  const publicHtml = fs.readFileSync(path.join(__dirname, '../../frontend/home.html'), 'utf8');
  const appHtml = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
  assert.match(home, /AMLProNetworkCapabilities\.cardSummary/);
  assert.match(intel, /AMLProNetworkCapabilities\.matrixHtml/);
  assert.match(publicHtml, /network-capabilities\.js[\s\S]*home\.js/);
  assert.match(appHtml, /network-capabilities\.js[\s\S]*intel\.js/);
});
