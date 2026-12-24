'use strict';
// S12.18.06: a request that failed is unknown. It never renders as zero, "none yet", "off" or an empty box.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function dashboards(responses = {}) {
  const ctx = {window: {}, location: {hash: ''}, document: {addEventListener() {}, querySelector: () => null, querySelectorAll: () => []}, escapeHtml: esc,
    fmtTime: v => v || '—', badgeClass: b => 'badge b-' + b, short: s => String(s), netName: n => n, setTimeout, Date, signedInUser: {role: 'investigator'},
    api: async u => { const k = Object.keys(responses).find(p => u.startsWith(p)); if (!k) throw new Error('failed'); return responses[k]; }};
  vm.runInNewContext(read('dashboards.js'), ctx);
  return ctx.window.__dashboards.D;
}

test('a tool dashboard that could not load shows unknown, not zero or nothing found', async () => {
  const D = dashboards();
  for (const page of ['overview', 'watchlist', 'screen', 'cases', 'safe', 'osint', 'assistant']) {
    const html = await D[page]();
    assert.match(html, /data-retry/, page);
    assert.match(html, /unknown\. Open this page again to retry/, page);
    assert.doesNotMatch(html, /class="ds-kpi-value">0<|No cases yet|No watched domains|No open critical|Nothing to chart|Not loaded/, page);
  }
});

test('confirmed empty results still read as empty', async () => {
  const D = dashboards({'/api/v1/cases': {items: []}, '/api/v1/osint/domain-watches': {items: []}, '/api/v1/monitoring/alerts': {items: [], counts: {}},
    '/api/v1/monitoring/status': {}, '/api/v1/workspace/watchlist': {items: []}});
  assert.match(await D.cases(), /No cases yet/);
  assert.match(await D.osint(), /No watched domains yet/);
  const monitor = await D.watchlist();
  assert.match(monitor, /No open critical or high alerts/);
  assert.doesNotMatch(monitor, /data-retry/);
});

test('system health says when a check did not run instead of reporting it off or clear', () => {
  const ctx = {document: {addEventListener() {}, getElementById: () => null}, location: {hash: ''}, window: {addEventListener() {}}, escapeHtml: esc, esc};
  ctx.globalThis = ctx;
  vm.runInNewContext(read('overview.js'), ctx);
  const html = ctx.overviewUx.healthRows({sanc: null, opts: null, mfa: null, pending: null, live: 0, total: null});
  assert.equal(html.match(/Could not be checked/g).length, 5);
  assert.doesNotMatch(html, /ov-check (ok|bad)|None waiting|Not loaded|Not set up|0 of 0/);
});

test('a page loader failure is written where the records would be, and admin pages say who can open them', () => {
  const src = read('intel.js'), from = src.indexOf('// A page that could not load'), to = src.indexOf("window.addEventListener('hashchange', showPage)");
  const nodes = {}, notes = [], added = [];
  const ctx = {$: id => (nodes[id] = nodes[id] || {innerHTML: ''}), esc, notify: m => notes.push(m),
    document: {querySelector: () => ({querySelector: () => added.length || null, insertAdjacentHTML: (_, h) => added.push(h)})}};
  vm.runInNewContext(src.slice(from, to), ctx);
  ctx.loadFailed('watchlist', new Error('<b>down</b>'));
  assert.match(nodes.wlTable.innerHTML, /Your watchlist could not be loaded, so do not read this as empty or clear/);
  assert.doesNotMatch(nodes.wlTable.innerHTML, /<b>/);
  ctx.noAccess('control'); ctx.noAccess('control');
  assert.equal(added.length, 1);
  assert.match(added[0], /Only the Super Admin/);
});
