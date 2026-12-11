'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;'), encodeURIComponent, Number, String, Object};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/backupadmin.js'), 'utf8'), ctx);
const ux = ctx.backupAdminUx;

test('drill result shows pass/fail with evidence', () => {
  assert.match(ux.drillHtml(null), /No restore drill yet/);
  const html = ux.drillHtml({passed: false, backup: 'b1', checked_at: '2026-12-11T10:00:00', integrity: 'ok', rows: {users: 3}, problems: ['<x>']});
  assert.match(html, /b-bad">Failed/);
  assert.match(html, /users 3/);
  assert.match(html, /&lt;x>/);
});

test('download links are built from the backup name only', () => {
  const html = ux.listHtml({items: [{name: 'amlpro-backup-20261211T100000Z', created_at: '2026-12-11T10:00:00', integrity: 'ok'}], interval_hours: 24, keep: 7, note: 'n'});
  assert.match(html, /href="\/api\/v1\/admin\/backups\/amlpro-backup-20261211T100000Z\/download"/);
  assert.match(html, /every 24 h, newest 7 kept/);
});
