'use strict';
// S8.19.10: report revision register and release form in the case report panel.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/casereport.js'), 'utf8');
const start = src.indexOf('  function renderRevisions');
const end = src.indexOf('  // S1.14.01: warning before export.');
assert.ok(start >= 0 && end > start, 'revision renderer anchors exist');
const { renderRevisions, renderReleaseForm } = new Function(src.slice(start, end) + '; return {renderRevisions, renderReleaseForm};')();

test('empty register says nothing has been released', () => {
  const html = renderRevisions({revisions: [], note: 'Register note'});
  assert.match(html, /No revision of this report has been released yet/);
  assert.match(html, /Register note/);
});

test('revisions show first release, re-issue, changed sections, summary and hashes', () => {
  const html = renderRevisions({revisions: [
    {revision: 3, label: 'R3', released_by: 'owner@example.test', released_at: '2026-12-23T10:00:00Z', reissue: false,
     changed_sections: [{key: 'findings', name: 'Findings'}, {key: 'timeline', name: 'Case timeline'}],
     change_summary: 'Added finding', content_sha256: 'c'.repeat(64), supersedes_sha256: 'b'.repeat(64)},
    {revision: 2, label: 'R2', released_by: 'owner@example.test', released_at: 't2', reissue: true, changed_sections: [],
     change_summary: '', content_sha256: 'b'.repeat(64), supersedes_sha256: 'a'.repeat(64)},
    {revision: 1, label: 'R1', released_by: 'owner@example.test', released_at: 't1', reissue: false, changed_sections: [],
     change_summary: '', content_sha256: 'a'.repeat(64), supersedes_sha256: null}]});
  for (const v of ['R3', 'R2', 'R1', 'Findings, Case timeline', 'Added finding', 'Re-issue, no case content changed',
    'First release', 'supersedes', 'c'.repeat(64)]) assert.ok(html.includes(v), 'missing ' + v);
  assert.ok(html.indexOf('R3') < html.indexOf('R1'));
});

test('summaries and names are escaped', () => {
  const html = renderRevisions({revisions: [{revision: 2, label: '<b>R2</b>', released_by: '<img src=x onerror=alert(1)>',
    changed_sections: [{key: 'x', name: '<script>alert(1)</script>'}], change_summary: '<svg onload=alert(1)>', content_sha256: 'x'}]});
  assert.ok(!html.includes('<script>') && !html.includes('<img') && !html.includes('<svg') && !html.includes('<b>R2'));
  assert.ok(html.includes('&lt;svg'));
});

test('release form names the next revision and the previewed hash, and promises no sending', () => {
  const first = renderReleaseForm({content_sha256: 'f'.repeat(64)}, 0);
  assert.match(first, /Release R1 \(PDF\)/);
  assert.match(first, /not needed for the first release/);
  assert.ok(first.includes('f'.repeat(64)));
  assert.match(first, /nothing is sent to anyone/);
  assert.match(first, /id="crReleaseSummary"[^>]*maxlength="1000"/);
  const later = renderReleaseForm({content_sha256: '"><script>'}, 2);
  assert.match(later, /Release R3 \(PDF\)/);
  assert.ok(!later.includes('not needed') && !later.includes('<script>'));
});

test('release posts the previewed content hash with the optional summary', () => {
  assert.match(src, /\/report\/release',\s*\n?\s*\{content_sha256: report\.content_sha256, \.\.\.ticked\(body\), \.\.\.\(summary \? \{change_summary: summary\} : \{\}\)\}/);
  assert.match(src, /\/report\/revisions'/);
});
