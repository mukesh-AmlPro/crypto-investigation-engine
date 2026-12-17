'use strict';
// S2.16.03: unknown token decimals are shown as base units, never as whole tokens; the impostor flag has a label.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/intel.js'), 'utf8');
const start = src.indexOf('function amountCell(');
const amountCell = new Function(src.slice(start, src.indexOf('\n', start)) + '; return amountCell;')();

test('rows with unknown decimals show raw base units with a plain label', () => {
  assert.equal(amountCell({amount: null, raw_amount: '1000000', data_quality: ['decimals_unknown']}),
    'unknown decimals (1000000 base units)');
  assert.equal(amountCell({amount: '2.5'}), '2.5');
  assert.equal(amountCell({amount: '2.5', data_quality: ['decimals_unknown']}), '2.5');
});

test('the impostor-token flag has an explanation and the amount cell uses amountCell', () => {
  assert.match(src, /unlisted_token_contract: 'Token uses the symbol of an issuer-listed asset/);
  assert.match(src, /<td>\$\{esc\(amountCell\(t\)\)\}<\/td>/);
});
