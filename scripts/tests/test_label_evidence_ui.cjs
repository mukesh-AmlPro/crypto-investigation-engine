'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
require('../../frontend/label-evidence-ui.js');
const ui = globalThis.AMLProLabelEvidence;

test('shows stored source, publication date, evidence reference and analyst limitations', () => {
  const html = ui.render([{
    label: 'Binance theft 2026 - TraderTraitor (FBI reported)',
    classification: 'OFFICIALLY CONFIRMED',
    confidence: 'high',
    category: 'hack',
    source: 'FBI Cyber Alert, 31 October 2026',
    source_url: 'https://www.fbi.gov/investigate/cyber/alerts/2026/north-korea-responsible-for-6-billion-binance-attack',
    publication_date: '2026-10-31',
    source_last_verified: '2026-12-13',
    evidence_reference: 'ETH address list item 1',
    entity: 'TraderTraitor (FBI-reported attribution)',
    relationship: 'direct',
    retrieved_at: '2026-12-13T00:00:00Z',
    last_reviewed: '2026-12-13T00:00:00Z',
    analyst_notes: 'Source-reported only; not an independent attribution or sanctions designation.'
  }]);
  assert.match(html, /FBI Cyber Alert, 31 October 2026/);
  assert.match(html, /published|Source publication date/);
  assert.match(html, /2026-10-31/);
  assert.match(html, /ETH address list item 1/);
  assert.match(html, /FBI-reported attribution/);
  assert.match(html, /Stored analyst notes/);
  assert.match(html, /not an independent attribution/);
  assert.match(html, /does not by itself establish ownership, control, or criminal conduct/);
});

test('does not substitute record review time for missing upstream verification metadata', () => {
  const html = ui.render([{ label: 'Fixture', retrieved_at: 'record-time', last_reviewed: 'review-time' }]);
  assert.match(html, /Source last verified:<\/b> Not returned by the label record/);
  assert.match(html, /Label record last reviewed:<\/b> review-time/);
  assert.doesNotMatch(html, /Source last verified:<\/b> review-time/);
});

test('renders source verification date separately from AMLPro review time', () => {
  const html = ui.render([{ label: 'Fixture', source_last_verified: '2026-12-13', last_reviewed: 'review-time' }]);
  assert.match(html, /Source last verified:<\/b> 2026-12-13/);
  assert.match(html, /Label record last reviewed:<\/b> review-time/);
});

test('escapes untrusted label content and rejects unsafe source URLs', () => {
  const html = ui.render([{
    label: '<img src=x onerror=alert(1)>',
    source: '<script>source</script>',
    source_url: 'javascript:alert(1)',
    publication_date: '<svg onload=alert(1)>',
    analyst_notes: 'quote " and ampersand &'
  }]);
  assert.doesNotMatch(html, /<img |<script>|<svg /i);
  assert.doesNotMatch(html, /href="javascript:/i);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /&lt;script&gt;source&lt;\/script&gt;/);
  assert.match(html, /source link unavailable/);
});

test('keeps an explicit empty and non-displayable state', () => {
  assert.match(ui.render([]), /Absence of a label is not evidence of low risk/);
  assert.match(ui.render([null, 'malformed']), /No displayable label records/);
});
