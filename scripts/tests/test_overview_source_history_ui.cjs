'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require('node:path').join(__dirname, '../../frontend/overview-source-history.js'), 'utf8');
const sandbox = { globalThis: { api: async () => ({ items: {} }) }, document: undefined };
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
function loadHarness() {
  const status = node('status'), output = node('output'), button = node('button');
  const card = { querySelector(selector) {
    return {
      '#ovSourceHistoryStatus': status,
      '#ovSourceHistoryOutput': output,
      '#ovSourceHistoryRefresh': button
    }[selector];
  } };
  return { status, output, button, card };
}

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
    sources: { history: [{ attribution: 'unknown', source_name: 'unsafe <script>', status: 'failed', checked_at: 'now', error_code: 'provider_error', events: [{ status: 'failed', checked_at: 'earlier', latency_ms: 15, error_code: 'provider_error' }] }] }
  } } });
  view.renderHistory(container, normalized, documentRef);
  assert.equal(container.children[0].children[0].textContent, '<img src=x> — DEGRADED, now');
  assert.equal(container.children[0].tag, 'details');  // closed until it is opened, or 40 networks fill the page
  assert.equal(container.children[0].open, undefined);
  assert.match(container.children[0].children[1].textContent, /Not recorded/);
  assert.match(container.children[0].children[3].textContent, /Source attribution unknown/);
  assert.match(container.children[0].children[3].textContent, /provider_error/);
  assert.match(container.children[0].children[4].textContent, /source check failed.*earlier.*15 ms/);
  assert.equal('innerHTML' in container.children[0].children[0], false);
});

test('shows an explicit empty state when the server returns no recorded history', () => {
  const container = node('div');
  view.renderHistory(container, [], documentRef);
  assert.match(container.children[0].textContent, /No stored network check history/);
});


test('shows loading before awaiting the authenticated history response', async () => {
  let finish;
  sandbox.globalThis.api = () => new Promise(resolve => { finish = resolve; });
  const h = loadHarness();
  const pending = view.load(h.card, documentRef);
  assert.equal(h.button.disabled, true);
  assert.match(h.status.textContent, /Loading stored health history/);
  finish({ items: {} });
  await pending;
  assert.equal(h.button.disabled, false);
  assert.match(h.status.textContent, /bounded stored checks/);
});

test('handles authorization failures without exposing server error text', async () => {
  sandbox.globalThis.api = async () => { const error = new Error('private response body'); error.status = 403; throw error; };
  const h = loadHarness();
  await view.load(h.card, documentRef);
  assert.match(h.status.textContent, /unavailable for this account/);
  assert.doesNotMatch(h.status.textContent, /private response/);
  assert.equal(h.button.disabled, false);
  assert.equal(h.output.children.length, 0);
});

test('reports a generic retryable error for failed history requests', async () => {
  sandbox.globalThis.api = async () => { throw new Error('provider URL with secret'); };
  const h = loadHarness();
  await view.load(h.card, documentRef);
  assert.match(h.status.textContent, /could not be loaded/);
  assert.doesNotMatch(h.status.textContent, /secret|provider URL/);
});

test('malformed network records cannot become an apparent empty history', () => {
  assert.equal(view.normalizeHistory({items:{ethereum:null}}), null);
  assert.equal(view.normalizeHistory({items:{ethereum:{events:[]}, bitcoin:[]}}), null);
});

test('sign-out discards the old history card even with its request pending', async () => {
  const requests = [];
  let hidden = false, initialize, observe, mounted;
  const shell = {classList:{contains:() => hidden}};
  const page = {classList:{contains:() => true}};
  const panels = {appendChild(card) { mounted = card; }};
  const document = {
    addEventListener(_, fn) { initialize = fn; },
    querySelector:() => page,
    getElementById: id => ({appShell:shell, ovPanels:panels, ovSourceHistoryCard:mounted})[id],
    createElement(tag) {
      return Object.assign(node(tag), {
        setAttribute() {}, addEventListener() {},
        append(...children) { children.forEach(child => this.appendChild(child)); },
        querySelector(selector) {
          if ('#' + this.id === selector) return this;
          for (const child of this.children) {
            const found = child.querySelector(selector);
            if (found) return found;
          }
          return null;
        },
        remove() { if (mounted === this) mounted = null; }
      });
    }
  };
  class Observer {
    constructor(fn) { observe = fn; }
    observe() {}
  }
  vm.runInNewContext(source, {document, MutationObserver:Observer,
    api: () => new Promise(resolve => requests.push(resolve))});
  initialize();
  const first = mounted;
  assert.equal(requests.length, 1);
  hidden = true;
  observe();
  assert.equal(mounted, null);
  hidden = false;
  observe();
  observe();
  assert.equal(requests.length, 2);
  assert.notEqual(first, mounted);
  requests[1]({items:{}});
  requests[0]({items:{ethereum:{events:[]}}});
  await new Promise(resolve => setImmediate(resolve));
  const output = mounted.querySelector('#ovSourceHistoryOutput');
  assert.match(output.firstChild.textContent, /No stored network check history/);
});
