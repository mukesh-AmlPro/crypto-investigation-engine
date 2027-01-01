'use strict';
// S7.20.01: the "Possible fake token" notice shows one line per token with the number of transfers. TEST FIXTURE data.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const intel = readFileSync(join(__dirname, '../../frontend/intel.js'), 'utf8');

test('the fake-token notice names how many transfers carried the token', () => {
  const a = intel.indexOf('const ts = t.token_safety;'), b = intel.indexOf("`<p class=\"hint\">${esc(ts.note)}</p></div>`", a);
  assert.ok(a > 0 && b > a);
  const esc = v => String(v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const line = new Function('esc', 'w', 'return `<p>' + intel.slice(a, b).split('ts.warnings.map(w => `<p>')[1].split('</p>`).join')[0] + '</p>`;');
  const many = line(esc, {text: 'Fake <b>', contract: '0xabc', transfers: 200});
  assert.match(many, /\(in 200 transfers\)/);
  assert.ok(!many.includes('<b>'));
  assert.doesNotMatch(line(esc, {text: 'x', contract: '0xabc', transfers: 1}), /transfers\)/);
});
