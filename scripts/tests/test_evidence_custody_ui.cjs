'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const app = fs.readFileSync('frontend/app.js', 'utf8');
const vault = fs.readFileSync('backend/app/evidence_vault.py', 'utf8');

function extractFunction(name) {
  const start = app.search(new RegExp('(?:async\\s+)?function\\s+' + name + '\\s*\\('));
  assert.notEqual(start, -1, name + ' should exist');
  const next = app.slice(start + 1).search(/\n(?:async\s+)?function\s+|\n\$\(/);
  return app.slice(start, next < 0 ? undefined : start + 1 + next).trim();
}
function ctx() {
  const c = vm.createContext({
    String, Array,
    escapeHtml: v => String(v ?? '').replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch])),
    caseDate: v => v ? 'D:' + v : '—',
  });
  vm.runInContext(extractFunction('renderCustody'), c);
  return c;
}

test('custody list renders each event, actor, failure outcome and limitations escaped', () => {
  const html = ctx().renderCustody({
    source: 'append-only hash-chained audit log', file: {sha256: 'a'.repeat(64)}, truncated: false, limit: 500,
    limitations: ['Copies after download cannot be tracked.'],
    events: [
      {label: 'Uploaded to the encrypted vault', actor_email: 'ana@example.test', actor_role: 'investigator',
       at: '2026-12-18T00:00:00Z', outcome: 'success', audit_entry_hash: 'b'.repeat(64)},
      {label: 'Download refused: integrity check failed', actor_email: '<img src=x>', at: '2026-12-18T01:00:00Z',
       outcome: 'failure', audit_entry_hash: 'c'.repeat(64)},
    ],
  });
  assert.match(html, /Uploaded to the encrypted vault/);
  assert.match(html, /ana@example\.test \(investigator\)/);
  assert.match(html, /<span class="tag plan">failure<\/span>/);
  assert.match(html, /Copies after download cannot be tracked\./);
  assert.match(html, /Audit hash b{16}…/);
  assert.ok(!html.includes('<img src=x>'), 'actor text must be escaped');
  assert.ok(!html.includes('Showing the first'));
});

test('empty and truncated custody records are stated, not hidden', () => {
  const c = ctx();
  assert.match(c.renderCustody({events: []}), /No custody events recorded for this file\./);
  assert.match(c.renderCustody({events: [], truncated: true, limit: 500}), /Showing the first 500 events only\./);
});

test('custody button calls the real backend route', () => {
  assert.match(app, /data-custody="'\+escapeHtml\(f\.id\)/);
  assert.match(extractFunction('showEvidenceCustody'), /\/evidence\/files\/'\+encodeURIComponent\(fileId\)\+'\/custody'/);
  assert.match(vault, /@router\.get\("\/\{case_id\}\/evidence\/files\/\{file_id\}\/custody"\)/);
});
