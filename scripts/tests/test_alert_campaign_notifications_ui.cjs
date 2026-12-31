'use strict';
// S6.17.02: the Delivery summary explains why a campaign repeat was not emailed or chatted again. Invented data only.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '..', '..', 'frontend', 'monitoring.js'), 'utf8');
const part = src.slice(src.indexOf('  function deliverySummary('), src.indexOf('  async function alertAction('));
const deliverySummary = new Function(part + '; return deliverySummary;')();

test('a held-back repeat names the first alert and the kind of match', () => {
  const grouped = {id: '1234abcd-0000-4000-8000-000000000000', kind: 'address', value: '0x' + 'a7'.repeat(20)};
  assert.equal(deliverySummary({deliveries: [], grouped_with: grouped}),
    'Email and chat not sent again: this repeats open alert 1234abcd (same outside address). Webhooks still receive it.');
  assert.equal(deliverySummary({deliveries: [{channel: 'Hook', delivered_at: 't', attempts: 1}], grouped_with: {...grouped, kind: 'transaction'}}),
    'Email and chat not sent again: this repeats open alert 1234abcd (same transaction). Webhooks still receive it. · Hook: delivered after 1 attempt(s)');
});

test('missing or malformed grouping keeps the existing wording', () => {
  for (const g of [null, undefined, 'x', {kind: 'address'}, {id: 7}]) {
    assert.match(deliverySummary({deliveries: [], grouped_with: g}), /^No channel delivery for this alert/);
  }
});
