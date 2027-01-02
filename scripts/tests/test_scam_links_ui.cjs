'use strict';
// S10.14: connected public scam reports for the Super Admin. SYNTHETIC TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = {escapeHtml: esc, fmtTime: t => t, document: {addEventListener() {}}};
ctx.globalThis = ctx;
vm.runInNewContext(read('scamlinks.js'), ctx);
const html = ctx.scamLinksUi.html;
const rep = (id, more = {}) => ({id, status: 'unverified', scam_type: 'phishing / wallet drainer', network: 'ethereum', address: '0x' + 'ab'.repeat(20), tx_hash: '', created_at: '2027-01-01T00:00:00Z', label_id: null, ...more});
const data = (groups, more = {}) => ({groups, groups_found: groups.length, groups_shown: groups.length, reports_read: 3, reports_total: 3, complete: true, note: 'This connects reports, not people.', ...more});
const mixed = {reports: [rep('RPT-A', {status: 'accepted', label_id: 'lab-1'}), rep('RPT-B', {tx_hash: '0xfeed'})], accepted: 1, unverified: 1, checked_only: false,
  first_reported: '2027-01-01T00:00:00Z', last_reported: '2027-01-02T00:00:00Z', links: [{kind: 'wallet', network: 'ethereum', value: '0x' + 'ab'.repeat(20), reports: ['RPT-A', 'RPT-B']}, {kind: 'website', network: null, value: 'drainer.example', reports: ['RPT-A', 'RPT-B']}]};

test('a group says why reports are connected and marks unverified ones', () => {
  const out = html(data([mixed]));
  assert.match(out, /Group 1: 2 reports/);
  assert.match(out, /1 accepted, 1 unverified/);
  assert.match(out, /Same wallet: <span class="mono"[^>]*>0xabab/);
  assert.match(out, /Same website cited: <span class="mono"[^>]*>drainer\.example<\/span> <span class="hint">in RPT-A, RPT-B/);
  assert.match(out, /b-ok">ACCEPTED/);
  assert.match(out, /b-warn">UNVERIFIED/);
  assert.match(out, /includes UNVERIFIED reports: claims nobody has checked yet/);
  assert.match(out, /A label was made from it\./);
  assert.match(out, /Transaction <span class="mono"[^>]*>0xfeed/);
  assert.match(out, /All 3 accepted and unverified reports were read\./);
  assert.match(out, /connects reports, not people/);
});

test('a checked group and partial reading are stated', () => {
  const checked = {...mixed, reports: [rep('RPT-A', {status: 'accepted'}), rep('RPT-B', {status: 'accepted'})], accepted: 2, unverified: 0, checked_only: true};
  const out = html(data([checked], {groups_found: 140, groups_shown: 100, reports_read: 5000, reports_total: 6200, complete: false}));
  assert.match(out, /Every report in this group was checked and accepted by a person/);
  assert.match(out, /Only the newest 5000 of 6200 accepted and unverified reports were read; older connections can be missing\./);
  assert.match(out, /100 of 140 groups are shown\./);
});

test('no group is not presented as unrelated, and public text is escaped', () => {
  assert.match(html(data([])), /That does not mean the reports are unrelated\./);
  const evil = '<img src=x onerror=alert(1)>';
  const out = html(data([{...mixed, reports: [rep(evil, {scam_type: evil, address: evil, tx_hash: evil, network: evil})], links: [{kind: evil, network: evil, value: evil, reports: [evil]}]}]));
  assert.doesNotMatch(out, /<img/);
});

test('the page loads the script once', () => {
  const index = read('index.html');
  assert.equal(index.split('src="scamlinks.js"').length, 2);
});
