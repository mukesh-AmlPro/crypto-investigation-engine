'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
require('../../frontend/case-evidence-ledger.js');

const ui = globalThis.caseEvidenceLedger;

test('ledger displays each provenance time with its source or server-recorded meaning', () => {
  const html = ui.renderLedger({
    evidence: [{
      id: 'E-1', evidence_type: 'url', label: 'Incident report', source: 'Official source',
      source_url: 'https://example.gov/report', captured_at: '2026-11-01T00:00:00Z',
      retrieved_at: '2026-12-01T00:00:00Z', published_at: '2026-10-20T00:00:00Z',
      created_at: '2026-12-02T00:00:00Z', created_by: 'analyst@example.test',
      verification_status: 'unverified', limitations: 'Source not independently validated',
      linked_findings: ['F-7'], reference: 'https://example.gov/report'
    }]
  });
  assert.match(html, /Evidence ID/);
  assert.match(html, /Captured \(source-reported\)/);
  assert.match(html, /Retrieved by AMLPro/);
  assert.match(html, /Published \(source-reported\)/);
  assert.match(html, /Added to case/);
  assert.match(html, /analyst@example\.test/);
  assert.match(html, /Source not independently validated/);
  assert.match(html, /F-7/);
  assert.match(html, /Open source/);
  assert.match(html, /does not prove source authenticity, attribution, or the truth/i);
});

test('vault-backed snapshot shows only returned digest and reuses existing vault actions', () => {
  const html = ui.renderLedger({
    can_edit: true,
    evidence: [{
      id: 'E-SNAP', evidence_type: 'investigation_snapshot', label: 'Graph snapshot',
      reference: 'sha256:abc', created_by: 'investigator', created_at: '2026-12-02T00:00:00Z',
      verification_status: 'integrity_verified_at_capture', retrieved_at: '2026-12-02T00:00:00Z',
      linked_findings: []
    }],
    evidence_files: [{
      id: 'FILE-1', evidence_id: 'E-SNAP', original_filename: 'investigation-snapshot.json',
      sha256: 'a'.repeat(64), size_bytes: 128, uploaded_by: 'investigator',
      uploaded_at: '2026-12-02T00:00:00Z', last_verification_result: 'intact',
      last_verified_at: '2026-12-02T00:01:00Z', available: true
    }]
  });
  assert.match(html, /Encrypted file in the evidence vault/);
  assert.match(html, /a{64}/);
  assert.match(html, /Download raw file/);
  assert.match(html, /Verify integrity/);
  assert.match(html, /SHA-256/);
});

test('read-only reviewer retains download but cannot be offered file verification', () => {
  const html = ui.renderLedger({
    can_edit: false,
    evidence: [{id:'E-F', evidence_type:'file', label:'Attachment', created_by:'analyst',
      verification_status:'integrity_verified', linked_findings:[]}],
    evidence_files: [{id:'FILE-2', evidence_id:'E-F', original_filename:'report.pdf',
      sha256:'b'.repeat(64), size_bytes:1, available:true}]
  });
  assert.match(html, /Download raw file/);
  assert.doesNotMatch(html, /Verify integrity/);
});

test('unknown case edit permission does not expose a verification action', () => {
  const html = ui.renderLedger({
    evidence: [{id:'E-P', evidence_type:'file', label:'Attachment', created_by:'analyst'}],
    evidence_files: [{id:'FILE-P', evidence_id:'E-P', original_filename:'report.pdf', sha256:'c'.repeat(64), available:true}]
  });
  assert.match(html, /Download raw file/);
  assert.doesNotMatch(html, /Verify integrity/);
});

test('legacy rows remain visible with explicit unavailable provenance and no fabricated hash', () => {
  const html = ui.renderLedger({
    evidence: [{id:'E-OLD', evidence_type:'note', label:'Legacy note', reference:'old reference',
      description:'Earlier record', created_by:'analyst', created_at:'2026-01-01T00:00:00Z'}]
  });
  assert.match(html, /Legacy note/);
  assert.match(html, /Unavailable \(not returned\)/);
  assert.match(html, /No raw-file digest was returned/);
  assert.match(html, /old reference/);
  assert.doesNotMatch(html, /SHA-256: [0-9a-f]{64}/);
});

test('server-controlled content is escaped and unsafe source URLs are rendered as text only', () => {
  const html = ui.renderLedger({
    evidence: [{id:'<script>', evidence_type:'file', label:'<img src=x onerror=alert(1)>',
      source:'<script>', source_url:'javascript:alert(1)', reference:'<svg onload=alert(1)>',
      created_by:'<script>', limitations:'<b>not verified</b>', linked_findings:['<F>']}]
  });
  assert.doesNotMatch(html, /<script>|<img|<svg|<b>not verified/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /&lt;svg onload=alert\(1\)&gt;/);
  assert.doesNotMatch(html, /href="javascript:/);
});

test('empty ledger and missing fields have truthful empty states', () => {
  assert.match(ui.renderLedger({evidence:[]}), /No evidence ledger records were returned/);
  assert.match(ui.renderLedger(null), /No evidence ledger records were returned/);
});
