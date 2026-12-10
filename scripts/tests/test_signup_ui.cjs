'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/signup.js'), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function load() {
  const ctx = { document: { getElementById: () => null, addEventListener() {}, querySelector: () => null }, escapeHtml,
    fmtTime: v => v, table: (h, rows) => `<table>${rows.map(r => r.join('|')).join('\n')}</table>` };
  runInNewContext(source, ctx);
  return ctx.signupUx;
}

test('sign-up requests are escaped and offer the right actions', () => {
  const html = load().rows([
    { id: 'u1', display_name: '<img src=x onerror=alert(1)>', email: 'a@x.test', organization: 'Acme "FIU"', created_at: 't', signup_status: 'pending' },
    { id: 'u2', display_name: 'Bob', email: 'b@x.test', organization: '', created_at: 't', signup_status: 'unverified' },
    { id: 'u3', display_name: 'Eve', email: 'e@x.test', organization: '', created_at: 't', signup_status: 'rejected' }]);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /Acme &quot;FIU&quot;/);
  const [p, u, r] = html.split('\n');
  assert.match(p, /data-su-approve="u1"/); assert.match(p, /data-su-reject="u1"/);
  assert.doesNotMatch(u, /data-su-approve/); assert.match(u, /Email not verified yet/);
  assert.match(r, /data-su-approve="u3"/); assert.doesNotMatch(r, /data-su-reject/);
});

test('empty list says so', () => {
  assert.match(load().rows([]), /No sign-up requests/);
});
