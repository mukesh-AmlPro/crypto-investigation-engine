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
  const out = latencyHtml({window_days: 7, basis: 'b', note: 'n', networks: [{network: 'bitcoin', measured: 3, median_seconds: 45, p90_seconds: 600, p95_seconds: 660, p99_seconds: 720, max_seconds: 900, target_seconds: 1200, within_target_percent: 66.7, unmeasured: 1}],
    sources: [{source: 'S<x>', measured: 2, median_seconds: 5, p95_seconds: 6, p99_seconds: 7, max_seconds: 8}], target_note: 'It is not a promise.',
    steps: {alert_to_first_message: {measured: 1, median_seconds: 4, p95_seconds: 4}, alert_to_acknowledged: {measured: 0, median_seconds: null, p95_seconds: null}, alert_to_resolved: {measured: 0, median_seconds: null, p95_seconds: null}},
    workload: {alerts_per_person_and_day: {days_with_alerts: 2, median: 3, p95: 5}, open_alert_age_hours: {open: 1, median: 7, p95: 7}}});
  assert.match(out, /<tr>bitcoin\|3\|45 s\|10\.0 min\|11\.0 min\|12\.0 min\|15\.0 min\|20\.0 min\|66\.7%\|1<\/tr>/);
  assert.match(out, /S&lt;x&gt;\|2\|5 s/);
  assert.match(out, /Acknowledged\|0\|—\|—/);
  assert.match(out, /Alerts for one person on one day\|2 person-days\|3\|5/);
  assert.match(out, /It is not a promise/);
  assert.match(latencyHtml({window_days: 7, networks: []}), /No monitoring alerts in this period/);
  assert.equal(latencyHtml(undefined), '');
});

test('messages that did not arrive are listed without their target (M04-03)', () => {
  const part = src.slice(src.indexOf('  function failedHtml('), src.indexOf('  function latencyHtml('));
  const failedHtml = new Function('escapeHtml', 'table', 'const e = v => escapeHtml(v);\n' + part + '; return failedHtml;')(escapeHtml, table);
  const out = failedHtml({failed: 1, waiting: 2, note: 'All alerts are in AMLPro.', items: [{last_attempt_at: 'T', title: '<b>', severity: 'high', kind: null, label: 'Team', owner: null, attempts: 4, status: 'error: HTTP 404'}]});
  assert.match(out, /1 failed for good, 2 waiting/);
  assert.match(out, /<tr>T\|&lt;b&gt;\|high\|removed channel · Team\|—\|4\|error: HTTP 404<\/tr>/);
  assert.equal(failedHtml(null), '');
});
