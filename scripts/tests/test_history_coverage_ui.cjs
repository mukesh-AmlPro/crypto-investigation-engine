'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
require('../../frontend/history-coverage-ui.js');
const ui = globalThis.AMLProHistoryCoverage;


function fixture(overrides = {}) {
  return {
    schema_version: 1,
    status: 'PARTIAL',
    provider_complete_history: false,
    next_cursor_present: true,
    next_cursor_state: 'present',
    evidence_basis: ['next_cursor_present', 'provider_complete_history_false'],
    warnings: [],
    note: 'Page-level provider evidence only; this does not establish complete blockchain history.',
    ...overrides
  };
}

test('shows an explicit partial page state and only human-readable evidence basis', () => {
  const html = ui.render(fixture());
  assert.match(html, /Most recently fetched address-history page:<\/b> Partial page/);
  assert.match(html, /Provider returned a continuation cursor/);
  assert.match(html, /Provider reported complete_history as false/);
  assert.match(html, /does not establish complete address or blockchain history/);
  assert.doesNotMatch(html, /confidence\s*:\s*\d/i);
  assert.match(html, /No numeric confidence score is produced/);
});

test('keeps provider-reported completeness distinct from independently verified completeness', () => {
  const html = ui.render(fixture({
    status: 'PROVIDER_REPORTED_COMPLETE',
    provider_complete_history: true,
    next_cursor_present: false,
    next_cursor_state: 'absent',
    evidence_basis: ['provider_complete_history_true']
  }));
  assert.match(html, /Provider-reported complete page/);
  assert.match(html, /Provider complete_history flag: true/);
  assert.match(html, /Continuation cursor returned: no/);
  assert.match(html, /page-level provider evidence only/);
});

test('distinguishes unverified and conflicting provider metadata', () => {
  const unverified = ui.render(fixture({ status: 'UNVERIFIED', provider_complete_history: null, next_cursor_present: false }));
  const conflict = ui.render(fixture({ status: 'CONFLICTING_METADATA', provider_complete_history: true, next_cursor_present: true }));
  assert.match(unverified, /Page completeness unverified/);
  assert.match(unverified, /Provider complete_history flag: unavailable/);
  assert.match(conflict, /Conflicting provider metadata/);
});

test('reports absent response metadata without treating it as an empty or complete history', () => {
  const html = ui.render(null);
  assert.match(html, /did not include page-level coverage metadata/);
  assert.match(html, /completeness is unknown/);
  assert.doesNotMatch(html, /complete page|complete blockchain history established/i);
});

test('escapes response text and never displays a raw continuation cursor', () => {
  const html = ui.render(fixture({
    status: '<script>alert(1)</script>',
    next_cursor: 'OPAQUE_PRIVATE_CURSOR',
    next_cursor_state: 'malformed',
    evidence_basis: ['untrusted <tag>'],
    warnings: ['provider <img src=x> warning'],
    note: '<svg onload=alert(1)>'
  }));
  assert.doesNotMatch(html, /<script>|<img |<svg /i);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /&lt;img src=x&gt;/);
  assert.match(html, /&lt;svg onload=alert\(1\)&gt;/);
  assert.doesNotMatch(html, /OPAQUE_PRIVATE_CURSOR/);
});

test('unknown schema and status are labelled without assigning a known meaning', () => {
  const html = ui.render(fixture({ schema_version: 2, status: 'FUTURE_STATE' }));
  assert.match(html, /Unsupported or unavailable coverage schema/);
  assert.match(html, /does not establish complete address or blockchain history/);
});

test('replaces the previous page summary instead of accumulating stale coverage cards', () => {
  let removed = false;
  let inserted = '';
  const container = {
    querySelector() { return { remove() { removed = true; } }; },
    insertAdjacentHTML(position, html) { inserted = position + ':' + html; }
  };
  ui.attach(container, fixture({ status: 'UNVERIFIED' }));
  assert.equal(removed, true);
  assert.match(inserted, /^beforeend:/);
  assert.match(inserted, /Page completeness unverified/);
});

test('passes the page response coverage object through the UI adapter', () => {
  let inserted = '';
  const container = {
    querySelector() { return null; },
    insertAdjacentHTML(position, html) { inserted = html; }
  };
  ui.attachPage(container, { coverage_confidence: fixture({ status: 'PARTIAL' }) });
  assert.match(inserted, /Partial page/);
  assert.match(inserted, /Page-level provider evidence only/);
});

test('a completion label cannot override contradictory continuation evidence', () => {
  const html = ui.render(fixture({status:'PROVIDER_REPORTED_COMPLETE', provider_complete_history:true}));
  assert.match(html, /Conflicting provider metadata/);
  assert.doesNotMatch(html, /Provider-reported complete page/);
  assert.match(ui.render(fixture({status:'constructor'})), /Unrecognized status: constructor/);
});

function pageFixture() {
  const source = require('node:fs').readFileSync(require.resolve('../../frontend/intel.js'), 'utf8');
  const handler = source.match(/\$\('wMore'\)\.addEventListener[\s\S]*?\n\}\);/)[0];
  const button = {addEventListener: (_, fn) => { button.click = fn; }};
  const pages = [], messages = [], requests = [];
  const context = {
    W:{profile:{address:'sample', network:'ethereum'}, cursor:'first', rows:[]},
    $: () => button, window:{AMLProHistoryCoverage:{attachPage: (_, data) => pages.push(data)}},
    api: () => new Promise((resolve, reject) => requests.push({resolve, reject})),
    notify: message => messages.push(message), renderTxRows() {}
  };
  require('node:vm').runInNewContext(handler, context);
  return {context, button, requests, pages, messages};
}

test('an earlier wallet page cannot affect a later investigation', async () => {
  for (const fail of [true, false]) {
    const {context, button, requests, pages, messages} = pageFixture();
    const pending = button.click();
    context.W = {profile:{address:'other'}, rows:[], cursor:'second'};
    if (fail) requests[0].reject(new Error('old wallet error'));
    else requests[0].resolve({items:[{tx_hash:'old'}]});
    await pending;
    assert.deepEqual(context.W.rows, []);
    assert.equal(context.W.cursor, 'second');
    assert.equal(button.disabled, true);
    assert.deepEqual(pages, []);
    assert.deepEqual(messages, []);
  }
});

test('malformed pages retain the cursor for retry and repeated cursors stop pagination', async () => {
  const {context, button, requests, pages, messages} = pageFixture();
  const malformed = button.click();
  requests[0].resolve({items:[null]});
  await malformed;
  assert.equal(button.disabled, false);
  assert.equal(context.W.cursor, 'first');
  assert.equal(pages.length, 0);
  const pending = button.click();
  await button.click();
  assert.equal(requests.length, 2);
  requests[1].resolve({items:[{tx_hash:'sample'}], next_cursor:'first'});
  await pending;
  assert.equal(context.W.rows.length, 1);
  assert.equal(button.disabled, true);
  assert.match(messages.at(-1), /Coverage remains uncertain/);
});
