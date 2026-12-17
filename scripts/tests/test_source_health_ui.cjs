'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const health = require('../../frontend/source-health.js');

test('source health displays empty, malformed, and stored check states honestly', () => {
  assert.match(health.render({}), /No network source checks have been recorded/);
  assert.match(health.render(null), /Source health data is unavailable/);
  const html = health.render({ethereum: {status: 'LIVE', latest_block: '200', checked_at: 'not-a-date'}});
  assert.match(html, /LIVE/);
  assert.match(html, /200/);
  assert.match(html, /Timestamp unavailable/);
  assert.doesNotMatch(html, /lag/i);
});

test('provider exception text is suppressed and dynamic values are escaped', () => {
  const html = health.render({'<img src=x>': {
    status: 'DEGRADED', error: 'provider URL included private data',
    latest_block: '<script>', checked_at: null,
    checks: {balance: 'failed: private endpoint path', history: 'partial: truncated'}
  }});
  assert.doesNotMatch(html, /<script>|<img/);
  assert.doesNotMatch(html, /private data|private endpoint path|truncated/);
  assert.match(html, /Source check reported an error/);
  assert.match(html, /Failed/);
  assert.match(html, /Partial coverage/);
});

test('the data transparency page loads the authenticated source health view', () => {
  const intel = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  const page = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
  assert.match(intel, /AMLProSourceHealth\.render/);
  assert.match(intel, /api\('\/api\/v1\/chains\/health'\)/);
  assert.match(page, /id="dsHealth"/);
  assert.match(page, /source-health\.js[\s\S]*intel\.js/);
});


test('health history displays bounded checks, freshness age, measured duration and explicit gaps', () => {
  const html = health.renderHistory({
    last_success_at: '2026-12-13T00:00:00Z', last_success_age_seconds: 3600,
    events: [
      {status: 'PARTIAL', checked_at: '2026-12-13T01:00:00Z', latest_block: '456', latency_ms: 925, error_code: 'coverage_partial'}
    ],
    sources: {
      history: [{source_id: 'unknown', source_name: null, attribution: 'unknown', status: 'partial',
        checked_at: '2026-12-13T01:00:00Z', last_success_at: null, latency_ms: 925, error_code: null,
        events: [{checked_at: '2026-12-13T01:00:00Z', status: 'partial', latency_ms: 925, error_code: null}]}]
    }
  });
  assert.match(html, /Last successful check/);
  assert.match(html, /age 1 hour/);
  assert.match(html, /PARTIAL/);
  assert.match(html, /456/);
  assert.match(html, /925 ms/);
  assert.match(html, /unknown attribution/);
  assert.match(html, /Health-check job history is unavailable in this response/);
  assert.match(html, /reference block height/);
  assert.match(html, /total measured balance\/history check/);
  assert.doesNotMatch(html, /https?:\/\//);
});

test('health history has explicit empty, malformed and unavailable age states', () => {
  assert.match(health.renderHistory(null), /No saved health history is available/);
  assert.match(health.renderHistory({last_success_at: null, events: [], sources: {}}), /Timestamp not recorded · age unavailable/);
  const missingAge = health.renderHistory({last_success_at: '2026-12-13T00:00:00Z', events: [], sources: {}});
  assert.match(missingAge, /age Age unavailable/);
  assert.match(health.renderHistory({events: [], sources: {}}), /No network check events/);
  assert.equal(health.serverAge(3600), '1 hour');
  assert.equal(health.serverAge(0), 'less than 1 minute');
  assert.equal(health.serverAge(null), 'Age unavailable');
  assert.equal(health.serverAge(-1), 'Age unavailable');
  assert.equal(health.serverAge('60'), 'Age unavailable');
  assert.equal(health.measuredDuration(0), '0 ms');
  assert.equal(health.measuredDuration(null), 'Unavailable');
});

test('history data is safely escaped and omits any raw provider details', () => {
  const html = health.renderHistory({
    last_success_at: '2026-12-13T00:00:00Z',
    events: [{status: '<script>', checked_at: 'bad-date', latest_block: '<img>', latency_ms: 3,
      error_code: 'provider_error', error: 'https://rpc.example/?token=PRIVATE_SENTINEL'}],
    sources: {
      balance: [{source_id: '<svg>', source_name: '<script>', attribution: 'identified', status: 'failed',
        checked_at: null, last_success_at: null, latency_ms: 4, error_code: 'provider_error',
        source_url: 'https://rpc.example/?token=PRIVATE_SENTINEL',
        events: [{status: 'failed', checked_at: null, latency_ms: 4, error_code: 'provider_error',
          source_url: 'https://rpc.example/?token=PRIVATE_SENTINEL'}]}]
    }
  });
  assert.doesNotMatch(html, /<script>|<img>|<svg>|PRIVATE_SENTINEL|rpc\.example/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /Age unavailable/, 'missing API age is never recomputed from the browser clock');
  assert.match(html, /provider_error/);
});

test('health history click uses authenticated API and shows a network event', async () => {
  const fs = require('node:fs');
  const vm = require('node:vm');
  const source = fs.readFileSync(path.join(__dirname, '../../frontend/source-health.js'), 'utf8');
  let clickHandler, requested = '';
  const panel = {hidden: true, dataset: {}, textContent: '', innerHTML: ''};
  const button = {disabled: false, setAttribute(name, value) { this[name] = value; },
    getAttribute(name) { return name === 'data-health-history' ? 'ethereum' : null; },
    parentNode: {}, nextElementSibling: panel};
  const context = {
    module: {exports: {}},
    document: {addEventListener(type, handler) { if (type === 'click') clickHandler = handler; }},
    window: {api: async url => { requested = url; return {items: {ethereum: {
      last_success_at: '2026-12-13T00:00:00Z', last_success_age_seconds: 1800,
      checked_at: '2026-12-13T01:00:00Z', check_age_seconds: 60,
      events: [{status: 'LIVE', checked_at: '2026-12-13T01:00:00Z', latest_block: '123', latency_ms: 50}],
      sources: {}
    }}, jobs: [{kind: 'admin_manual', status: 'failed', duration_ms: 1000, error_code: 'internal_error'}]}; }}
  };
  vm.runInNewContext(source, context);
  const event = {target: {closest: () => button}};
  await clickHandler(event);
  assert.match(requested, /^\/api\/v1\/chains\/health\/history\?network=ethereum&limit=20$/);
  assert.equal(panel.hidden, false);
  assert.equal(panel.dataset.loaded, 'true');
  assert.match(panel.innerHTML, /123/);
  assert.match(panel.innerHTML, /50 ms/);
  assert.match(panel.innerHTML, /Administrator-triggered check/);
  assert.match(panel.innerHTML, /failed/);
  assert.match(panel.innerHTML, /observation age 1 minute/);
  assert.match(panel.innerHTML, /age 30 minutes/);
  assert.equal(button['aria-expanded'], 'true');
});


test('bounded job history displays fixed outcomes and scheduler limitations', () => {
  const html = health.renderJobs([{
    kind: 'scheduled_full', status: 'completed',
    started_at: '2026-12-13T00:00:00Z', finished_at: '2026-12-13T00:06:00Z',
    duration_ms: 360000, network_count: 40, live_count: 20, partial_count: 10,
    degraded_count: 5, offline_count: 3, other_count: 2, error_code: null
  }]);
  assert.match(html, /Scheduled full check/);
  assert.match(html, /completed/);
  assert.match(html, /360000 ms/);
  assert.match(html, /Total 40/);
  assert.match(html, /LIVE 20/);
  assert.match(html, /PARTIAL 10/);
  assert.match(html, /DEGRADED 5/);
  assert.match(html, /OFFLINE 3/);
  assert.match(html, /does not prove that a production scheduler was configured or ran/);
  assert.match(html, /monitoring was continuous/);
});

test('job history distinguishes empty and unavailable API states', () => {
  assert.match(health.renderJobs([]), /No health-check job records are available/);
  assert.match(health.renderJobs(null), /Health-check job history is unavailable/);
  assert.match(health.renderJobs({}), /Health-check job history is unavailable/);
});

test('job history escapes values and never emits provider URLs or secrets', () => {
  const html = health.renderJobs([{
    kind: '<img src=x>', status: '<script>',
    started_at: '<svg>', finished_at: 'bad-date', duration_ms: -1,
    network_count: '<img>', live_count: 0, partial_count: 0, degraded_count: 0,
    offline_count: 0, other_count: 0, error_code: 'https://rpc.example/?token=PRIVATE_SENTINEL'
  }]);
  assert.doesNotMatch(html, /<img|<script|<svg|rpc\.example|PRIVATE_SENTINEL/);
  assert.match(html, /Unrecognized check type/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /Unavailable/);
  assert.match(html, /Safe error code/);
  assert.doesNotMatch(html, /https?:\/\//);
});


test('history loading error presents a clear message without provider details', async () => {
  const fs = require('node:fs');
  const vm = require('node:vm');
  const source = fs.readFileSync(path.join(__dirname, '../../frontend/source-health.js'), 'utf8');
  let clickHandler;
  const panel = {hidden: true, dataset: {}, textContent: '', innerHTML: ''};
  const button = {disabled: false, setAttribute(name, value) { this[name] = value; },
    getAttribute() { return 'ethereum'; }, parentNode: {}, nextElementSibling: panel};
  const context = {
    module: {exports: {}},
    document: {addEventListener(type, handler) { if (type === 'click') clickHandler = handler; }},
    window: {api: async () => { const error = new Error('secret endpoint https://rpc.example/?token=private'); error.status = 503; throw error; }}
  };
  vm.runInNewContext(source, context);
  await clickHandler({target: {closest: () => button}});
  assert.match(panel.textContent, /Could not load saved health history/);
  assert.doesNotMatch(panel.textContent, /rpc\.example|private/);
  assert.equal(button.disabled, false);
});
