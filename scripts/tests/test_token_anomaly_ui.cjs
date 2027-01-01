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

test('provider agreement results read as plain sentences (S2.16.01)', () => {
  const s0 = src.indexOf('function agreementText(');
  const s1 = src.indexOf("$('wCompare')", s0);
  const agreementText = new Function(src.slice(s0, s1) + '; return agreementText;')();
  assert.match(agreementText({status: 'AGREE', common: 4, source_a: {host: 'a'}, source_b: {host: 'b'}, window_from: 'w'}), /Sources agree: 4 transfer\(s\) match between a and b since w\./);
  assert.match(agreementText({status: 'DISAGREE', source_a: {host: 'a'}, source_b: {host: 'b'}, only_in_a: [1], only_in_b: [], amount_mismatch: [1, 2]}),
    /1 only in the first, 0 only in the second, 2 with different amounts\. Neither source is presumed right\./);
  assert.equal(agreementText({status: 'SINGLE_SOURCE', note: 'Only one source'}), 'Only one source');
  assert.match(agreementText({status: 'AGREE', common: 1, source_a: {host: 'a'}, source_b: {host: 'c'}, amount_not_comparable: [1], sources_not_used: [{host: 'b'}]}),
    /1 could not be compared because a source gave no amount\. Not used: b \(refused\)\./);
});

test('history coverage results read as plain sentences (S2.16.02)', () => {
  const s0 = src.indexOf('function completenessText(');
  const s1 = src.indexOf("$('wCompleteness')", s0);
  const completenessText = new Function(src.slice(s0, s1) + '; return completenessText;')();
  assert.equal(completenessText({status: 'PARTIAL', transactions_read: 3, pages_read: 2, provider_reported_transactions: 10, percent_read: 30}),
    'History partial: 3 transaction(s) read in 2 page(s) of 10 reported by the provider (30%).');
  assert.match(completenessText({status: 'COMPLETE', transactions_read: 3, pages_read: 1, provider_reported_transactions: null}), /the provider has no further page/);
  assert.match(completenessText({status: 'UNVERIFIED', transactions_read: 5, pages_read: 5, history_error: 'x'}), /Coverage unverified/);
});
