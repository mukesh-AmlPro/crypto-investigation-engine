'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const health = require('../../frontend/source-health.js');

test('source health displays empty, malformed, and stored check states honestly', () => {
  assert.match(health.render({}), /No network source checks have been recorded/);
  assert.match(health.render(null), /Source health data is unavailable/);
  const html = health.render({ethereum: {status: 'LIVE', latest_block: '200', checked_at: 'not-a-date'}});
  assert.match(html, /LIVE/);
  assert.match(html, /200/);
  assert.match(html, /Timestamp unavailable/);
  assert.doesNotMatch(html, /lag/i);
});

test('provider exception text is suppressed and dynamic values are escaped', () => {
  const html = health.render({'<img src=x>': {
    status: 'DEGRADED', error: 'provider URL included private data',
    latest_block: '<script>', checked_at: null,
    checks: {balance: 'failed: private endpoint path', history: 'partial: truncated'}
  }});
  assert.doesNotMatch(html, /<script>|<img/);
  assert.doesNotMatch(html, /private data|private endpoint path|truncated/);
  assert.match(html, /Source check reported an error/);
  assert.match(html, /Failed/);
  assert.match(html, /Partial coverage/);
});

test('the data transparency page loads the authenticated source health view', () => {
  const intel = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  const page = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
  assert.match(intel, /AMLProSourceHealth\.render/);
  assert.match(intel, /api\('\/api\/v1\/chains\/health'\)/);
  assert.match(page, /id="dsHealth"/);
  assert.match(page, /source-health\.js[\s\S]*intel\.js/);
});
