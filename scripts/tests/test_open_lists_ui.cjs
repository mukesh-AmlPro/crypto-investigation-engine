'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'), String};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/osint.js'), 'utf8'), ctx);
const ux = ctx.osintUx;
const data = {listed: true, matched: 'bad.<x>', list_date: '2026-09-23', domains_in_list: 54023, note: 'not proof'};

test('phishing list result names the match, the list date and its limits', () => {
  const html = ux.phishListHtml({status: 'ok', source: 'List', data});
  assert.match(html, /bad\.&lt;x> is reported/);
  assert.match(html, /2026-09-23.*not proof/);
  assert.match(ux.phishListHtml({status: 'ok', source: 'List', data: {...data, listed: false}}), /not among 54,023/);
  assert.match(ux.phishListHtml({status: 'disabled', source: 'List', data: null}), /List: /);
  assert.equal(ux.phishListHtml(undefined), '');
});

test('source register shows a clear status and never links an unsafe address', () => {
  const html = ux.registerHtml({reviewed: '2026-12-23', note: 'n', states: {in_use: 'In use', blocked: 'Do not collect'}, sources: [
    {name: 'A<', gives: 'g', state: 'in_use', terms: 'MIT', url: 'https://a.test'},
    {name: 'B', gives: 'g', state: 'blocked', terms: 't', url: 'javascript:alert(1)'}]});
  assert.match(html, /b-ok">In use/);
  assert.match(html, /b-bad">Do not collect/);
  assert.match(html, /A&lt;/);
  assert.doesNotMatch(html, /javascript:/);
});
