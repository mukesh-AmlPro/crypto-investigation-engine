'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/shared-watches.js'), 'utf8');
const ctx = {escapeHtml: s => String(s == null ? '' : s).replace(/</g, '&lt;').replace(/"/g, '&quot;'), fmtTime: s => s, table: (h, rows) => rows.map(r => r.join('|')).join('\n')};
vm.runInNewContext(source, ctx);
const {html} = ctx.sharedWatchesUi;

test('empty state says who can see the list', () => {
  const out = html({shared_with: [], shared_with_me: [], note: 'n'});
  assert.match(out, /Only you can see your watched wallets/);
  assert.match(out, /No teammate shares a watchlist with you/);
  assert.match(out, /including ones you add later/);
});

test('shared wallets are escaped and carry no action buttons', () => {
  const out = html({shared_with: [{id: 'u"1', email: 'a@x', name: '<b>', active: 0}], note: 'View only.', shared_with_me: [
    {address: '<img>', network: 'bitcoin', owner_email: 'o@x', monitoring_on: false, open_alerts: 2, recent_alerts: [{alert_type: 'flagged_inflow', severity: 'high', status: 'open', created_at: 'T'}]}]});
  assert.doesNotMatch(out, /<img>|<b>/);
  assert.match(out, /data-unshare="u&quot;1"/);
  assert.match(out, /can no longer sign in/);
  assert.match(out, /monitoring is off\|2\|flagged inflow \(high, open\)/);
  assert.doesNotMatch(out.slice(out.indexOf('Shared with you')), /<button/);
});
