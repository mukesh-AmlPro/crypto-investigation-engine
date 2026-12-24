'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const context = { escapeHtml };
runInNewContext(readFileSync(join(__dirname, '../../frontend/txreplace.js'), 'utf8'), context);
const bad = '<img src=x onerror=alert(1)>';

test('hostile chain and provider text is escaped', () => {
  const evm = context.txReplacementHtml({ outcome: 'DIFFERENT', label: bad, warnings: [bad], notes: [bad], basis: bad, sender: bad,
    mined: { tx_hash: bad, to: bad, amount: bad, asset: bad, data_label: bad, token_to: bad },
    differences: [{ field: bad, original: bad, mined: bad }], history: [{ at: bad, what: bad }], history_note: bad });
  const btc = context.txReplacementHtml({ phase: 'REPLACED', replacement: { txid: bad },
    comparison: { outcome: 'REPLACED', label: bad, warnings: [], notes: [bad], differences: [], outputs: [{ address: bad, amount: bad }] } });
  for (const html of [evm, btc]) { assert.doesNotMatch(html, /<img/); assert.match(html, /&lt;img/); }
});
