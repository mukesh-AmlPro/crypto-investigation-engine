'use strict';
// S11.7.01: Control centre shows provider quota alerts from the server; values are escaped.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/controlcentre.js'), 'utf8');
const start = src.indexOf('  function providerLimitsHtml(');
const end = src.indexOf('  async function load()');
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const table = (head, rows) => '<table>' + head.join('|') + rows.map(r => '<tr>' + r.join('|') + '</tr>').join('') + '</table>';
const providerLimitsHtml = new Function('escapeHtml', 'table', 'const e = s => escapeHtml(s);\n' + src.slice(start, end) + '; return providerLimitsHtml;')(escapeHtml, table);

test('alerts are shown by level with advice, and hosts are tabulated', () => {
  const html = providerLimitsHtml({window_hours: 24, note: 'n', alerts: [
    {host: 'a.test', level: 'exhausted', message: 'a.test refused <b>x</b>', advice: 'Add a free key'},
    {host: 'b.test', level: 'warning', message: 'paused', advice: 'retrying'}],
    hosts: [{host: 'a.test', rate_limited: 7, circuit_open: 0, budget_exhausted: 1, circuit_open_now: true}]});
  assert.match(html, /<div class="message error" role="status"><b>a\.test refused &lt;b&gt;x&lt;\/b&gt;<\/b>/);
  assert.match(html, /<div class="notice" role="status"><b>paused<\/b>/);
  assert.match(html, /<tr>a\.test\|7\|0\|1\|yes<\/tr>/);
});

test('quiet periods and missing data are stated plainly', () => {
  assert.match(providerLimitsHtml({window_hours: 24, alerts: [], hosts: []}), /No provider refused requests or was paused/);
  assert.equal(providerLimitsHtml(undefined), '');
  assert.match(providerLimitsHtml({alerts: [], hosts: [], error: 'OSError'}), /Provider limit records unavailable \(OSError\)/);
});

test('heavy-request capacity is summarised from the server figures', () => {
  const s = src.slice(src.indexOf('  function capacityHtml('), src.indexOf('  async function load()'));
  const capacityHtml = new Function('escapeHtml', 'const e = v => escapeHtml(v);\n' + s + '; return capacityHtml;')(escapeHtml);
  assert.equal(capacityHtml(undefined), '');
  assert.match(capacityHtml({in_flight: 1, limit_per_worker: 4, admitted_since_start: 9, refused_since_start: 2, last_refused_at: 'T', note: '<n>'}),
    /1 of 4 running now · 9 admitted · 2 refused as busy \(last T\)<\/p><p class="hint">&lt;n&gt;/);
});

test('alert delay per network is tabulated in readable units (S6.12)', () => {
  const s3 = src.slice(src.indexOf('  function latencyHtml('), src.indexOf('  async function load()'));
  const latencyHtml = new Function('escapeHtml', 'table', 'const e = v => escapeHtml(v);\n' + s3 + '; return latencyHtml;')(escapeHtml, table);
  const out = latencyHtml({window_days: 7, basis: 'b', note: 'n', networks: [{network: 'bitcoin', measured: 3, median_seconds: 45, p90_seconds: 600, max_seconds: 900, unmeasured: 1}]});
  assert.match(out, /<tr>bitcoin\|3\|45 s\|10\.0 min\|15\.0 min\|1<\/tr>/);
  assert.match(latencyHtml({window_days: 7, networks: []}), /No monitoring alerts in this period/);
  assert.equal(latencyHtml(undefined), '');
});
