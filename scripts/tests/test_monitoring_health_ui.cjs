'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
require('../../frontend/monitoring-health.js');

const ui = globalThis.monitoringHealthUi;

test('per-watch endpoint URL encodes the existing watch identifier', () => {
  assert.equal(ui.healthUrl('watch/one ?'), '/api/v1/monitoring/health/watch%2Fone%20%3F');
});

test('renders returned timestamps, status and measured delay without changing their meaning', () => {
  const html = ui.renderHealth({
    watch_id: 'w-1',
    last_check_at: '2026-12-13T01:00:00Z',
    last_attempt_at: '2026-12-13T01:00:00Z',
    last_success_at: '2026-12-13T01:00:00Z',
    next_check_at: '2026-12-13T01:15:00Z',
    next_check_is_estimate: true,
    check_state: 'pending_current_cycle',
    missed_runs: 0,
    retry_state: 'scheduled',
    retry_after: null,
    last_alert_delay_seconds: 12.5,
    last_alert_delay_measured_at: '2026-12-13T00:59:00Z',
    last_alert_delay_basis: 'source timestamp to alert insertion; provider indexing affects measurement',
    failure: null
  });
  assert.match(html, /Last successful check/);
  assert.match(html, /2026-12-13T01:15:00Z · estimated from the polling cycle/);
  assert.match(html, /Pending in current polling cycle/);
  assert.match(html, /Missed runs<\/th><td>0/);
  assert.match(html, /12\.5 seconds/);
  assert.match(html, /provider indexing delay and source timestamp quality affect it/i);
  assert.match(html, /does not claim a pure detection-latency measurement or real-time streaming/i);
});

test('missing values remain unavailable instead of being presented as zero or a schedule', () => {
  const html = ui.renderHealth({
    next_check_at: null, next_check_is_estimate: false, missed_runs: null,
    last_alert_delay_seconds: null, retry_after: null
  });
  assert.equal((html.match(/Unavailable/g) || []).length >= 7, true);
  assert.doesNotMatch(html, /Missed runs<\/th><td>0/);
  assert.doesNotMatch(html, /0 seconds/);
});

test('failure details are limited to API-provided sanitized summary and escaped', () => {
  const html = ui.renderHealth({
    failure: {code: 'provider_timeout', summary: 'Timeout <script>alert(1)</script>', recorded_at: '2026-12-13T00:00:00Z'},
    last_alert_delay_basis: 'Observed source time to alert creation'
  });
  assert.match(html, /provider_timeout/);
  assert.match(html, /Timeout &lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /stack|token|secret/i);
});

test('unknown future check and retry states are shown explicitly without invented labels', () => {
  const html = ui.renderHealth({check_state: 'future_state', retry_state: 'new_retry_state'});
  assert.match(html, /future_state/);
  assert.match(html, /new_retry_state/);
});

test('loading, success, and failure updates use accessible status semantics', () => {
  assert.match(ui.renderHealthState('loading'), /role="status"[^>]*>Loading per-watch health/);
  const success = ui.renderHealthState('success', {last_check_at:'2026-12-13T01:00:00Z'});
  assert.match(success, /role="status"[^>]*>Health response received for this watch/);
  assert.match(success, /Last check/);
  assert.match(ui.renderHealthState('error'), /role="alert"[^>]*>Health details could not be loaded/);
  const invalid = ui.renderHealthState('success', null);
  assert.match(invalid, /role="alert"/);
  assert.match(invalid, /API returned no health record/);
  assert.match(ui.renderHealthState('unknown'), /role="alert"/);
});

test('impact distinguishes gaps from elapsed time and missing measurements', () => {
  const html = ui.renderHealth({outage_impact: {status: 'gap_reported', unresolved_gap_alerts: 2, seconds_since_success: 0}});
  assert.match(html, /Coverage gap reported/);
  assert.match(html, /Unresolved coverage alerts: 2/);
  assert.match(html, /last successful check: 0 seconds/);
  assert.match(html, /does not measure downtime/);
  const legacy = ui.renderHealth({outage_impact: {status: '<bad>', seconds_since_success: -1}});
  assert.match(legacy, /Coverage unknown/);
  assert.match(legacy, /last successful check: Unknown/);
  assert.doesNotMatch(legacy, /<bad>/);
});

test('outage summary identifies affected watches, bounds and escaped addresses', () => {
  const html = ui.outageSummary({assessed: 100, truncated: true, next_watch: 'cursor', counts: {disabled: 2, unknown: 3},
    attention: [{network: 'BTC', address: '<fixture>', status: 'gap_reported'}]});
  assert.match(html, /100 assessed · 1 needs attention · 3 unknown · 2 disabled/);
  assert.match(html, /Counts cover this page only/);
  assert.match(html, /Next watches/);
  assert.doesNotMatch(html, /Previous watches/);
  const last = ui.outageSummary({assessed: 1, truncated: false, attention: []}, 2);
  assert.match(last, /Page 2/);
  assert.match(last, /Previous watches/);
  assert.doesNotMatch(last, /Next watches/);
  assert.match(html, /BTC · &lt;fixture&gt; · Coverage gap/);
  assert.equal(ui.outageSummary(null), '');
});

test('monitor status navigates older watches, returns and recovers from an expired cursor', async () => {
  const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/monitoring.js'), 'utf8');
  const handlers = {};
  const urls = [];
  let expired = false;
  const panel = {
    insertAdjacentHTML(_, html) { this.html = html; },
    querySelector(key) { return {addEventListener: (_, fn) => { handlers[key] = fn; }}; },
    append(button) { this.retry = button; },
  };
  const context = {
    monitoringHealthUi: ui,
    document: {createElement: () => ({addEventListener(_, fn) { this.click = fn; }})},
    $: id => id === 'monCoverage' ? panel : {},
    api: async url => {
      urls.push(url);
      if (expired && url.includes('?')) throw new Error('expired');
      return {outage_summary: {attention: [], assessed: 1, truncated: !url.includes('?'), next_watch: 'watch/one'}};
    },
  };
  require('node:vm').runInNewContext(source.slice(source.indexOf('let statusRequest'), source.indexOf('function confirmationSummary')), context);
  await context.loadStatus();
  await handlers['[data-impact-next]']();
  assert.match(panel.html, /Page 2/);
  assert.equal(urls.at(-1), '/api/v1/monitoring/status?after_watch=watch%2Fone');
  await handlers['[data-impact-back]']();
  assert.match(panel.html, /Page 1/);
  expired = true;
  await handlers['[data-impact-next]']();
  assert.equal(panel.retry.textContent, 'Reload newest watches');
  await panel.retry.click();
  assert.equal(urls.at(-1), '/api/v1/monitoring/status');
});
