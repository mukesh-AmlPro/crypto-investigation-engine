'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'), String};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/osint.js'), 'utf8'), ctx);
const ux = ctx.osintUx;

test('campaign sightings use UTC order, inclusive date zoom and monthly grouping', () => {
  const sec = {status: 'ok', data: [
    {first_seen: '2026-01-03', malware: '<unsafe>', threatfox_id: 3},
    {first_seen: '2026-01-02 01:00:00 +02:00', last_seen: '2026-01-02 03:00:00 UTC', threatfox_id: 2}
  ]};
  const html = ux.campaignTimeline(sec);
  assert.ok(html.indexOf('2026-01-01T23:00') < html.indexOf('2026-01-02T03:00'));
  assert.ok(html.indexOf('#2') < html.indexOf('#3'));
  assert.match(html, /&lt;unsafe>/);
  assert.match(html, /1 date-only/);
  assert.match(html, /<th>Thu<\/th>(?:<td[^>]*>0<\/td>){23}<td[^>]*>1</);
  const zoom = ux.campaignTimeline(sec, '2026-01-02', '2026-01-02', true);
  assert.match(zoom, /<h4>2026-01<\/h4>/);
  assert.match(zoom, /Last seen/);
  assert.doesNotMatch(zoom, /First seen|#3/);
  assert.match(ux.campaignTimeline(sec, '2026-02-01', '2026-01-01'), /Start date/);
});

test('campaign timeline distinguishes unavailable, invalid and bounded observations', () => {
  assert.equal(ux.campaignTimeline({status: 'unavailable', data: [{}]}), '');
  assert.equal(ux.campaignTimeline({status: 'ok', data: []}), '');
  const invalid = ux.campaignTimeline({status: 'ok', data: [
    {first_seen: '2026-02-30'}, {first_seen: '2026-01-03', last_seen: '2026-01-01'}
  ]});
  assert.match(invalid, /4 missing/);
  assert.match(invalid, /No dated sightings/);
  const time = '2026-01-01T00:00:00Z';
  const bounded = ux.campaignTimeline({status: 'ok', data: Array(101).fill({first_seen: time, last_seen: time})});
  assert.match(bounded, /100 of 101/);
  assert.equal(bounded.match(/First seen/g).length, 100);
  assert.doesNotMatch(bounded, /Last seen/);
});

test('wallet evidence shows the reported reference as escaped text only', () => {
  const html = ux.iocHtml({status: 'ok', data: [{threatfox_id: '42', reference: '<img src=x>'}]});
  assert.match(html, /ThreatFox #42/);
  assert.match(html, /Reported reference: &lt;img/);
  assert.doesNotMatch(html, /<img|href=/);
  assert.match(ux.iocHtml({status: 'unavailable'}), /unavailable/);
  assert.match(ux.iocHtml({status: 'ok', data: []}), /does not mean it is safe/);
});
const meta = {source: 'RDAP', retrieved_at: '2026-12-11T10:00:00+00:00', status: 'ok'};

test('registration shows facts, source and the no-contacts note', () => {
  const html = ux.rdapHtml({...meta, data: {registrar: '<R>', created: '2026-12-01T00:00:00Z', status: [], nameservers: ['ns1.x']}});
  assert.match(html, /&lt;R>/);
  assert.match(html, /2026-12-01/);
  assert.match(html, /Registrant contact details are not read/);
  assert.match(html, /Source: RDAP · 2026-12-11 10:00 UTC/);
});

test('unavailable sources say so instead of showing empty facts', () => {
  assert.match(ux.dnsHtml({source: 'DNS', retrieved_at: 'x', status: 'unavailable', data: null}), /No DNS data/);
  assert.match(ux.flagsHtml([]), /No flag does not mean the website is safe/);
});

test('archive links only to web.archive.org and open safely', () => {
  const html = ux.wbHtml({...meta, data: {latest_snapshot: '20261201000000', snapshot_url: 'https://web.archive.org/web/2026/x'}});
  assert.match(html, /2026-12-01/);
  assert.match(html, /rel="noopener noreferrer nofollow"/);
});
