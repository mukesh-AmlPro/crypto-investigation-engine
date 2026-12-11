'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/overview.js'), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ctx = { document: { addEventListener() {} }, escapeHtml, short: v => String(v).slice(0, 8) };
runInNewContext(source, ctx);
const ux = ctx.overviewUx;

test('workspace lists are escaped and show empty states', () => {
  const html = ux.caseRows([{ id: 'AML-1', title: '<img src=x onerror=1>', status: 'open', priority: 'high', network: 'ethereum', updated_at: new Date().toISOString() }]);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /p-high/);
  assert.match(ux.caseRows([]), /No cases yet/);
  assert.match(ux.alertRows([]), /No open alerts/);
  assert.match(ux.invRows([]), /Nothing saved yet/);
});

test('platform health flags missing sanctions data and email', () => {
  const html = ux.healthRows({ sanc: {}, opts: { email_code: false }, mfa: { enabled: true, recovery_codes_remaining: 9 }, pending: 2, live: 30, total: 37 });
  assert.match(html, /Not loaded/);
  assert.match(html, /Not set up/);
  assert.match(html, /2 waiting/);
  assert.match(html, /ov-check bad/);
});

test('compliance hotspots are escaped, sourced and clickable', () => {
  const html = ux.hotspotHtml([
    { category: 'Sanctioned', name: '<b>Entity</b>', network: 'ethereum', address: '0xabc', source: 'OFAC SDN' },
    { category: 'Reported phishing', name: 'bc1q…', network: 'bitcoin', address: 'bc1qxyz', source: 'Reviewed incident report' }]);
  assert.doesNotMatch(html, /<b>Entity/);
  assert.match(html, /data-ov-example="0xabc"/);
  assert.match(html, /ov-hot-tag sanc/);
  assert.match(html, /ov-hot-tag rep/);
  assert.match(html, /title="OFAC SDN · ethereum · 0xabc"/);
  assert.equal(ux.hotspotHtml([]), '');
});
