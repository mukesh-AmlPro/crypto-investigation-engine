'use strict';
// S1.13.01: unusual sign-in alert and event list in the workspace. Values are escaped; buttons are real actions.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/app.js'), 'utf8');
const pick = name => { const i = src.indexOf('function ' + name + '('); assert.ok(i >= 0, name); let depth = 0, j = src.indexOf('{', i);
  for (; j < src.length; j++) { if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break; } return src.slice(i, j + 1); };
const env = pick('escapeHtml') + '\nfunction caseDate(v){return String(v);}\n' + pick('renderSignInAlert') + '\n' + pick('renderSecurityEvents');
const { renderSignInAlert, renderSecurityEvents } = new Function(env + '; return {renderSignInAlert, renderSecurityEvents};')();

test('sign-in alert lists the server explanations and escapes them', () => {
  assert.equal(renderSignInAlert(null), '');
  assert.equal(renderSignInAlert([]), '');
  const html = renderSignInAlert(['Sign-in from a <b>new</b> network']);
  assert.match(html, /Unusual sign-in noticed/);
  assert.match(html, /&lt;b&gt;new&lt;\/b&gt;/);
  assert.match(html, /revoke other sessions and change your password/);
});

test('security events show device, network, explanation and a review action only when unreviewed', () => {
  assert.match(renderSecurityEvents([]), /No unusual sign-ins recorded/);
  const html = renderSecurityEvents([
    {id: 'e1', created_at: 't1', device: 'Firefox on Linux', network: '198.51.100.0/24', explanations: ['new device'], acknowledged_at: null},
    {id: 'e2"><x', created_at: 't2', device: '<img>', network: 'n', explanations: [], acknowledged_at: 't3'}]);
  assert.match(html, /Firefox on Linux · network 198\.51\.100\.0\/24/);
  assert.match(html, /data-security-event="e1">This was me<\/button>/);
  assert.match(html, /<span class="tag">Reviewed<\/span>/);
  assert.match(html, /&lt;img&gt;/);
  assert.doesNotMatch(html, /e2"><x/);
});

test('both sign-in paths show the alert and the sessions panel loads the events', () => {
  assert.equal((src.match(/bootAuthenticatedWorkspace\(\);showSignInAlert\(r\.sign_in_alert\)/g) || []).length, 2);
  assert.match(src, /async function refreshSessions\(\)\{\n refreshSecurityEvents\(\);/);
  assert.match(src, /'\/api\/v1\/auth\/security-events\/'\+encodeURIComponent\(b\.dataset\.securityEvent\)\+'\/acknowledge'/);
});
