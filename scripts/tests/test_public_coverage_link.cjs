'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const html = fs.readFileSync(path.join(__dirname, '../../frontend/home.html'), 'utf8');
const start = html.indexOf('<section id="networks"');
const end = html.indexOf('<section', start + 1);
const coverage = html.slice(start, end < 0 ? undefined : end);

test('public network Coverage section links to generated capabilities safely', () => {
  assert.notEqual(start, -1, 'public network coverage section is present');
  assert.match(coverage,
    /<a\b(?=[^>]*href="https:\/\/github\.com\/mukesh-AmlPro\/crypto-investigation-engine\/blob\/main\/docs\/NETWORK_STATUS\.md")(?=[^>]*target="_blank")(?=[^>]*rel="noopener noreferrer")[^>]*>View per-network capabilities and data sources<\/a>/);
});
