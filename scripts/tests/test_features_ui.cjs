'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null},
  window: {addEventListener() {}}, location: {hash: ''}, CSS: {escape: String}, setInterval() {}, escapeHtml: s => String(s).replace(/</g, '&lt;')};
ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/features.js'), 'utf8'), ctx);
const {apply, adminHtml} = ctx.featureSwitches;

test('modules that are off disappear from the menu and come back when on', () => {
  const link = {style: {display: ''}};
  ctx.document.querySelectorAll = sel => (sel === '.nav a[href="#osint"]' ? [link] : []);
  apply([{key: 'osint', page: 'osint', name: 'OSINT', enabled: false}]);
  assert.equal(link.style.display, 'none');
  apply([{key: 'osint', page: 'osint', name: 'OSINT', enabled: true}]);
  assert.equal(link.style.display, '');
});

test('admin table shows switches, server-forced modules and who changed them (escaped)', () => {
  const html = adminHtml([
    {key: 'osint', name: '<OSINT>', about: 'x', enabled: false, setting: false, server_disabled: false, updated_by: 'admin@example.test', updated_at: '2026-12-11T14:00:00'},
    {key: 'analytics', name: 'Analytics', enabled: false, setting: true, server_disabled: true}]);
  assert.match(html, /data-feature="osint"/);
  assert.doesNotMatch(html, /data-feature="osint" checked/);
  assert.match(html, /&lt;OSINT>/);
  assert.match(html, /Off \(server setting\)/);
  assert.doesNotMatch(html, /data-feature="analytics"/);
  assert.match(html, /admin@example.test<br>2026-12-11 14:00/);
});
