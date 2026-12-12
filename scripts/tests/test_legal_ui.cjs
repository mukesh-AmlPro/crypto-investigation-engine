'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');

test('operator line never invents details', () => {
  const ctx = {document: {readyState: 'loading', addEventListener() {}}, fetch: () => Promise.reject(new Error('x'))};
  vm.runInNewContext(read('sitefooter.js'), ctx);
  assert.equal(ctx.siteFooterUx.operatorLine({}), '');  // nothing invented and no placeholder text
  assert.equal(ctx.siteFooterUx.operatorLine({operator_name: 'A Ltd', operator_address: 'Jaipur', contact_email: 'a@b.in'}), 'A Ltd · Jaipur · a@b.in');
});

test('legal page covers the required sections', () => {
  const html = read('legal.html');
  for (const id of ['privacy', 'rights', 'cookies', 'terms', 'refunds', 'disclaimer', 'grievance', 'contact']) assert.match(html, new RegExp(`id="${id}"`));
  assert.match(html, /Digital Personal Data Protection Act, 2023/);
  assert.match(html, /Data Protection Board of India/);
  assert.doesNotMatch(html, /18 or older/);  // owner decision 2026-12-12: no age line
  assert.match(html, /free of charge/);
  assert.doesNotMatch(html, /there is no public sign-up/);
});

test('data-collecting forms ask for consent', () => {
  assert.match(read('index.html'), /id="suTerms" required/);
  assert.match(read('signup.js'), /accept_terms:/);
  assert.match(read('report.html'), /id="rConsent" required/);
  assert.match(read('report.js'), /consent: \$\('rConsent'\)\.checked/);
  for (const f of ['home.html', 'products.html', 'report.html', 'legal.html', 'index.html']) assert.match(read(f), /sitefooter\.js/, f);
});

test('no third-party scripts, embeds or tracking on public pages', () => {
  for (const f of ['home.html', 'products.html', 'report.html', 'legal.html', 'index.html', '404.html', 'share.html']) {
    assert.doesNotMatch(read(f), /<(script|iframe|img|link)[^>]+(src|href)="https?:\/\//i, f);
    assert.doesNotMatch(read(f), /google-analytics|googletagmanager|facebook\.net|hotjar|clarity\.ms/i, f);
  }
});
