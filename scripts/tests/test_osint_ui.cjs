'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'), String};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/osint.js'), 'utf8'), ctx);
const ux = ctx.osintUx;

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
