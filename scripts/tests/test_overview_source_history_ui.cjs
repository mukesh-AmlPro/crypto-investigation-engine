'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require('node:path').join(__dirname, '../../frontend/overview-source-history.js'), 'utf8');
const sandbox = { globalThis: {}, document: undefined };
vm.runInNewContext(source, sandbox);
const view = sandbox.globalThis.overviewSourceHistory;

function node(tag) {
  return {
    tag, textContent: '', children: [], className: '', firstChild: null,
    appendChild(child) { this.children.push(child); this.firstChild = this.children[0] || null; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); this.firstChild = this.children[0] || null; }
  };
}
const documentRef = { createElement: node };

test('normalizes the authenticated health-history response and bounds each event list', () => {
  const normalized = view.normalizeHistory({ items: { ethereum: {
    last_success_at: '2026-12-13T10:00:00Z',
    events: Array.from({ length: 7 }, (_, i) => ({ status: 'DEGRADED', checked_at: String(i) })),
    sources: { history: [{ source_id: 'unknown', attribution: 'unknown' }] }
  } } });
  assert.equal(normalized.length, 1);
  assert.equal(normalized[0].events.length, 5);
  assert.equal(normalized[0].lastSuccess, '2026-12-13T10:00:00Z');
  assert.equal(normalized[0].sources.history[0].attribution, 'unknown');
});

test('rejects absent or malformed items instead of treating them as a healthy empty result', () => {
  assert.equal(view.normalizeHistory(null), null);
  assert.equal(view.normalizeHistory({}), null);
  assert.equal(view.normalizeHistory({ items: [] }), null);
});

test('distinguishes missing last-success metadata from a recorded timestamp', () => {
  const normalized = view.normalizeHistory({ items: {
    bitcoin: { events: [], sources: {} },
    ethereum: { last_success_at: '2026-12-12T00:00:00Z' }
  } });
  assert.equal(normalized[0].lastSuccess, null);
  assert.equal(view.displayValue(normalized[0].lastSuccess), 'Not recorded');
  assert.equal(view.displayValue(normalized[1].lastSuccess), '2026-12-12T00:00:00Z');
});

test('renders response values as text and preserves unknown source attribution', () => {
  const container = node('div');
  const normalized = view.normalizeHistory({ items: { '<img src=x>': {
    last_success_at: null,
    events: [{ status: 'DEGRADED', checked_at: 'now', checks: { history: 'rate_limited' } }],
    sources: { history: [{ attribution: 'unknown', source_name: 'unsafe <script>', status: 'failed', checked_at: 'now', error_code: 'provider_error' }] }
  } } });
  view.renderHistory(container, normalized, documentRef);
  assert.equal(container.children[0].children[0].textContent, '<img src=x>');
  assert.match(container.children[0].children[1].textContent, /Not recorded/);
  assert.match(container.children[0].children[3].textContent, /Source attribution unknown/);
  assert.match(container.children[0].children[3].textContent, /provider_error/);
  assert.equal('innerHTML' in container.children[0].children[0], false);
});

test('shows an explicit empty state when the server returns no recorded history', () => {
  const container = node('div');
  view.renderHistory(container, [], documentRef);
  assert.match(container.children[0].textContent, /No stored network check history/);
});
