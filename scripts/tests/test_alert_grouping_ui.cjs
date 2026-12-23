'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const src = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/monitoring.js'), 'utf8');
const ctx = {e: s => String(s == null ? '' : s).replace(/</g, '&lt;'), fmtTime: s => 'T' + s, addrLink: (n, a) => a};
const cut = (from, to) => src.slice(src.indexOf(from), src.indexOf(to));
vm.runInNewContext(cut('  function flaggedSummary', '  const sevClass') + cut('  function groupFormHtml', '  async function showGroupForm'), ctx);

test('the grouping form gives reasons, preselects no alert and escapes text', () => {
  const html = ctx.groupFormHtml('a1', {note: 'n', cases: [{id: 'c1', title: '<img>', reasons: ['the case is about this wallet']}, {id: 'c2', title: 'B', reasons: ['x']}],
    alerts: [{id: 'a2', title: 'Alert', severity: 'high', created_at: '1', reason: 'same wallet'}]});
  assert.doesNotMatch(html, /<img>/);
  assert.equal((html.match(/ checked/g) || []).length, 1);
  assert.match(html, /name="case" value="c1" checked/);
  assert.match(html, /the case is about this wallet/);
  assert.match(html, /same wallet/);
  assert.doesNotMatch(ctx.groupFormHtml('a1', {cases: [], alerts: [], note: ''}), /<form/);
});

test('an outgoing flagged alert names the recipient, not the sender', () => {
  const html = ctx.flaggedSummary({alert_type: 'flagged_outflow', details: {flagged: [{source: 'Organisation blacklist', reason: 'Hacker'}]}});
  assert.match(html, /Recipient is flagged — Organisation blacklist: Hacker/);
});
