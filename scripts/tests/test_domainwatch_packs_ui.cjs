'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;')};
for (const f of ['domainwatch.js', 'packs.js']) vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/' + f), 'utf8'), ctx);

test('domain timeline lists baseline and changes, escaped', () => {
  const html = ctx.domainWatchUx.timelineHtml({domain: 'x.test', note: 'n', events: [
    {at: 't1', kind: 'baseline', changes: [{field: 'registrar', before: null, after: '<R>'}]},
    {at: 't2', kind: 'changed', changes: [{field: 'nameservers', before: ['a'], after: ['b']}]}]});
  assert.match(html, /&lt;R>/);
  assert.match(html, /\[&quot;b&quot;\]/);
  assert.match(ctx.domainWatchUx.listHtml([]), /No watched domains yet/);
});

test('packs: investigators get no publish button', () => {
  const d = {versions: [{source: 'S', version: 2, rows: 5, added: 1, removed: 0, sha256: 'a'.repeat(64), published_at: '2026-12-18T00:00', published_by: 'x'}],
    sources: [{source: 'S', labels: 5}], note: 'n'};
  assert.doesNotMatch(ctx.packsUx.bodyHtml(d, false), /apPublish/);
  assert.match(ctx.packsUx.bodyHtml(d, true), /id="apPublish"/);
});
