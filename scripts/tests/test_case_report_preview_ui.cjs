'use strict';
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/casereport.js'), 'utf8');
const start = src.indexOf('  function renderReportPreview');
const end = src.indexOf('  document.addEventListener');
assert.ok(start >= 0 && end > start, 'report preview renderer anchors exist');
const renderReportPreview = new Function(src.slice(start, end) + '; return renderReportPreview;')();

test('report preview renders returned report provenance and limitations', () => {
  const html = renderReportPreview({
    report_id: 'RPT-20261213-ABCD1234', generated_at: '2026-12-13T10:00:00Z', generated_by: 'analyst@example.test',
    content_sha256: 'f'.repeat(64), case: {id:'case-1',title:'Wallet review'},
    transactions: [{network:'ethereum',tx_hash:'0xdeadbeef',note:'Provider receipt checked'}],
    findings: { 'Verified fact': [{text:'Observed transfer',by:'analyst@example.test',at:'2026-12-12T09:00:00Z'}] },
    evidence_references: [{type:'transaction',label:'Incident transfer',reference:'0xdeadbeef',added_by:'analyst@example.test',at:'2026-12-12T09:00:00Z'}],
    evidence_files: [{name:'receipt.json',sha256:'a'.repeat(64),uploaded_by:'analyst@example.test',at:'2026-12-12T09:00:00Z'}],
    investigations: [{id:'inv-1',title:'Trace snapshot',snapshot_sha256:'b'.repeat(64),graph:{edges:[{tx_hash:'0xdeadbeef'}]}}],
    timeline: [{event_type:'finding_added',actor:'analyst@example.test',created_at:'2026-12-12T09:00:00Z'}],
    sanctions_dataset:'2026-12-12T00:00:00Z',limitations:['Built only from stored case records.']
  });
  for (const value of ['RPT-20261213-ABCD1234','analyst@example.test','f'.repeat(64),'0xdeadbeef',
    'Verified fact','receipt.json','snapshot SHA-256','finding_added','2026-12-12T00:00:00Z',
    'Built only from stored case records.']) assert.ok(html.includes(value), 'missing ' + value);
  assert.match(html, /does not perform live blockchain lookups/i);
  assert.match(html, /no editable executive-summary field/i);
});

test('untrusted case narrative is escaped before preview insertion', () => {
  const html = renderReportPreview({
    report_id:'r', case:{title:'<img src=x onerror=alert(1)>'},
    findings:{Hypothesis:[{text:'<script>alert(1)</script>',by:'<b>actor</b>'}]},
    limitations:['<svg onload=alert(1)>']
  });
  assert.ok(!html.includes('<script>'));
  assert.ok(!html.includes('<img'));
  assert.ok(!html.includes('<svg'));
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(html.includes('&lt;img'));
});

test('missing report sections have explicit empty states', () => {
  const html = renderReportPreview({case:{id:'case-2'}});
  assert.match(html, /No transactions linked to the case/);
  assert.match(html, /No typed findings recorded/);
  assert.match(html, /No evidence references recorded/);
  assert.match(html, /No saved investigations linked/);
  assert.match(html, /No case events returned/);
  assert.match(html, /No sanctions snapshot available/);
});

test('preview fetch is case-scoped, reuses JSON report provenance, and exposes loading and failure states', () => {
  assert.match(src, /\/api\/v1\/cases\/.*\/report\?format=json/);
  assert.match(src, /Loading report evidence/);
  assert.match(src, /Report preview unavailable/);
  assert.match(src, /selectedCaseId !== caseId/);
  assert.match(src, /crPreviewBtn/);
});

test('report preview warns about masked sensitive findings before export and escapes them', () => {
  const html = renderReportPreview({case: {id: 'case-9'}, sensitive_information_check: {
    finding_count: 2, high_severity_count: 1, note: 'Warning only: nothing was removed.',
    findings: [{location: 'Case description', kind: 'possible seed phrase', severity: 'high', sample: 'ab************yz'},
               {location: 'finding 1', kind: 'Indian PAN', severity: 'medium', sample: '<b>AB</b>'}]}});
  assert.match(html, /Check before sharing: 2 possible sensitive items \(1 wallet secret or credential\)/);
  assert.match(html, /class="message error" role="alert"/);
  assert.match(html, /Case description: possible seed phrase <code>ab\*+yz<\/code>/);
  assert.match(html, /&lt;b&gt;AB&lt;\/b&gt;/);
  assert.doesNotMatch(html, /<b>AB<\/b>/);
});

test('report preview states a clean or missing sensitive check plainly', () => {
  assert.match(renderReportPreview({case: {id: 'c'}, sensitive_information_check: {finding_count: 0, findings: [], note: 'n'}}),
    /Sensitive information check: nothing found/);
  assert.match(renderReportPreview({case: {id: 'c'}}), /Sensitive information check unavailable/);
  const medium = renderReportPreview({case: {id: 'c'}, sensitive_information_check: {finding_count: 1, high_severity_count: 0,
    findings: [{location: 'x', kind: 'e-mail address', sample: 'ab***om'}]}});
  assert.match(medium, /class="notice" role="alert"/);
});

test('S1.14: found values can be ticked for a blacked-out copy, and hostile ids stay text', () => {
  const evil = '"><img src=x>';
  const html = renderReportPreview({case: {id: 'c'}, sensitive_information_check: {finding_count: 60, high_severity_count: 0, note: 'n', findings: [{id: 'Case title#1', location: 'Case title', kind: 'e-mail address', sample: 'a*b'}, {id: evil, location: evil, kind: evil, sample: evil}]}});
  assert.match(html, /<input type="checkbox" data-black-out="Case title#1">/);
  assert.doesNotMatch(html, /<img/);
  assert.match(html, /58 more are not listed/);
  assert.match(html, /The case, its evidence files and their SHA-256 stay as they are/);
  for (const form of ['pdf', 'html', 'json', 'zip']) assert.match(html, new RegExp(`data-black-out-copy="${form}"`));
  assert.doesNotMatch(renderReportPreview({case: {id: 'c'}, sensitive_information_check: {finding_count: 1, findings: [{location: 'x', kind: 'y', sample: 'z'}]}}), /data-black-out/, 'an older report without ids offers no ticks');
  assert.match(src, /\/report\/redacted'/);
});
