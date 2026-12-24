'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const source = fs.readFileSync(path.join(__dirname, '../../frontend/alertcampaigns.js'), 'utf8');
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const html = runInNewContext(source + ';globalThis.alertCampaignsHtml', {escapeHtml: esc, netName: n => n, fmtTime: t => t,
  addrLink: (n, a) => esc(a), txLink: (n, a) => esc(a)});
const group = extra => ({kind: 'address', network: 'ethereum', value: '<img src=x>', alert_count: 60, wallet_count: 1, highest_severity: 'high', alert_types: ['large_transaction'],
  first_at: 'a', last_at: 'b', first_to_review: '1', alerts: Array(50).fill({}), open_count: 60, ...extra});

test('nothing to group shows nothing, unless the list was cut', () => {
  assert.equal(html({items: [], group_count: 0, days: 7}), '');
  assert.match(html({items: [], group_count: 0, days: 7, partial: true, alerts_read: 2000, note: 'N'}), /Only the newest 2000 alerts/);
});
test('counts, limits and hostile text', () => {
  const out = html({items: [group(), group({kind: 'transaction', alerts: [], open_count: 0})], group_count: 3, days: 7, services_left_out: 1, note: 'N'});
  assert.match(out, /Acknowledge 50 of 60 open/);
  assert.equal(out.match(/data-campaign-ack/g).length, 1);
  assert.match(out, /Only the first 2 groups/);
  assert.match(out, /1 watched wallet /);
  assert.doesNotMatch(out, /<img/);
});
