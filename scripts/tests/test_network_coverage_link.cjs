'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const html = fs.readFileSync(path.join(__dirname, '../../frontend/home.html'), 'utf8');
const start = html.indexOf('<section id="networks"');
const end = html.indexOf('<section', start + 1);
const coverage = html.slice(start, end < 0 ? undefined : end);

test('public Coverage section links to dated all-network evidence safely', () => {
  assert.notEqual(start, -1, 'public network coverage section is present');
  assert.match(coverage,
    /<a\b(?=[^>]*href="https:\/\/github\.com\/mukesh-AmlPro\/crypto-investigation-engine\/blob\/main\/NETWORK_STATUS\.md")(?=[^>]*target="_blank")(?=[^>]*rel="noopener noreferrer")[^>]*>View the dated 40-network capability and provider evidence register<\/a>/);
});
