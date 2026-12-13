'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../frontend/monitoring.js'), 'utf8');
const groupId = 'a'.repeat(64);
const alertId = '123e4567-e89b-12d3-a456-426614174000';
const sampleGroup = {
  group_id: groupId, watch_id: 'watch-1', rule: 'large_transaction', alert_count: 2,
  status_counts: {open: 1, acknowledged: 1, resolved: 0}, highest_severity: 'high',
  priority_score: 63, suggested_priority: 'high', effective_priority: 'high',
  priority_components: {severity: {points: 30}, evidence: {points: 20}, exposure: {points: 10}, freshness: {points: 3}, recurrence: {points: 0}},
  priority_limitations: 'Triage priority only; not a risk score, attribution, or conclusion of wrongdoing.',
  latest_alert_id: alertId
};

async function makeHarness({groups = [sampleGroup], groupError = false} = {}) {
  const nodes = new Map();
  let onPage;
  const calls = [], notices = [];
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {
      id, value: '', innerHTML: '', dataset: {}, classList: {add() {}, remove() {}},
      addEventListener(type, callback) { this[type] = callback; },
      scrollIntoView() {}
    });
    return nodes.get(id);
  };
  const api = async (url, options = {}) => {
    calls.push({url, options});
    if (url === '/api/v1/monitoring/status') return {background_job: false, interval_minutes: 5, coverage: 'test coverage'};
    if (url === '/api/v1/monitoring/assignees') return {items: []};
    if (url === '/api/v1/monitoring/alerts?limit=50') return {items: [], has_more: false};
    if (url === '/api/v1/monitoring/alerts/' + alertId) return {id: alertId, title: 'Linked alert', status: 'open'};
    if (url.startsWith('/api/v1/monitoring/alert-groups/') && options.method === 'POST') return {ok: true};
    if (url.startsWith('/api/v1/monitoring/alert-groups?')) {
      if (groupError) throw new Error('untrusted provider detail');
      const offset = Number(new URLSearchParams(url.split('?')[1]).get('offset') || 0);
      return {items: offset ? [] : groups, has_more: offset === 0, group_count: 51, offset, next_offset: offset === 0 ? 50 : null};
    }
    if (url === '/api/v1/monitoring/preferences') return {email_enabled: false, min_severity: 'low'};
    return {};
  };
  vm.runInNewContext(script, {
    $: node,
    escapeHtml: value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])),
    fmtTime: String, addrLink: (network, address) => String(address), txLink: String,
    table: (_headers, rows) => rows.map(row => row.join('|')).join('\n'),
    URLSearchParams, location: {hash: '#watchlist', search: '', pathname: '/app'},
    history: {replaceState() {}}, signedInUser: {email: 'analyst@example.test'}, openCase() {},
    api, notify: (message, kind) => notices.push({message, kind}),
    document: {addEventListener(_type, callback) { callback(); }},
    window: {addEventListener(_type, callback) { onPage = callback; }}, setInterval() { return 1; }
  });
  onPage();
  await new Promise(resolve => setImmediate(resolve));
  return {node, calls, notices};
}

function click(tableNode, selector, dataset = {}) {
  const target = {closest: candidate => candidate === selector ? {dataset, disabled: false} : null};
  tableNode.click({target});
}

test('loads authenticated server groups and explains score limits', async () => {
  const h = await makeHarness();
  click(h.node('alTable'), '[data-server-priority-groups]');
  await new Promise(resolve => setImmediate(resolve));
  const html = h.node('alTable').innerHTML;
  assert.ok(h.calls.some(call => call.url === '/api/v1/monitoring/alert-groups?limit=50&offset=0'));
  assert.match(html, /Triage score: 63\/100/);
  assert.match(html, /Explain score components/);
  assert.match(html, /not a risk score, attribution, or conclusion of wrongdoing/);
  assert.match(html, /Amounts are not valued across assets/);
  assert.doesNotMatch(html, /untrusted provider detail/);
});

test('posts an analyst rationale through the audited override endpoint and refreshes groups', async () => {
  const h = await makeHarness();
  click(h.node('alTable'), '[data-server-priority-groups]');
  await new Promise(resolve => setImmediate(resolve));
  const form = {dataset: {priorityOverrideForm: groupId}, elements: {priority: {value: 'critical'}, rationale: {value: 'Repeated observed alerts require urgent review.'}}};
  h.node('alTable').submit({target: {closest: selector => selector === '[data-priority-override-form]' ? form : null}, preventDefault() {}});
  await new Promise(resolve => setImmediate(resolve));
  const call = h.calls.find(item => item.options.method === 'POST');
  assert.ok(call);
  assert.equal(call.url, '/api/v1/monitoring/alert-groups/' + groupId + '/priority-override');
  assert.deepEqual(JSON.parse(call.options.body), {priority: 'critical', rationale: 'Repeated observed alerts require urgent review.'});
  assert.ok(h.notices.some(item => item.message === 'Analyst priority override recorded.'));
  assert.ok(h.calls.filter(item => item.url.startsWith('/api/v1/monitoring/alert-groups?')).length >= 2);
});

test('group pagination uses the server next offset', async () => {
  const h = await makeHarness();
  click(h.node('alTable'), '[data-server-priority-groups]');
  await new Promise(resolve => setImmediate(resolve));
  click(h.node('alTable'), '[data-group-page-offset]', {groupPageOffset: '50'});
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(h.calls.some(item => item.url === '/api/v1/monitoring/alert-groups?limit=50&offset=50'));
  assert.match(h.node('alTable').innerHTML, /No groups on this page/);
});

test('API failures show an unavailable state without mock evidence', async () => {
  const h = await makeHarness({groupError: true});
  click(h.node('alTable'), '[data-server-priority-groups]');
  await new Promise(resolve => setImmediate(resolve));
  assert.match(h.node('alTable').innerHTML, /Server-side alert groups are unavailable or could not be loaded/);
  assert.doesNotMatch(h.node('alTable').innerHTML, /Watch watch-1|Triage score: 63/);
  assert.doesNotMatch(h.node('alTable').innerHTML, /untrusted provider detail/);
});

test('server-group action opens the existing individual-alert workflow', async () => {
  const h = await makeHarness();
  click(h.node('alTable'), '[data-server-priority-groups]');
  await new Promise(resolve => setImmediate(resolve));
  click(h.node('alTable'), '[data-focus-group-alert]', {focusGroupAlert: alertId});
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(h.calls.some(item => item.url === '/api/v1/monitoring/alerts/' + alertId));
  assert.match(h.node('alPagination').innerHTML, /Showing the alert from your email/);
});
