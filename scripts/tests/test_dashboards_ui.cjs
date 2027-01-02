'use strict';
// S12.21 primary dashboards: every figure comes from an API response, every link opens a real page, text is escaped.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const root = path.join(__dirname, '../../frontend');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
function load(responses, admin = false) {
  const calls = [];
  const ctx = {window: {}, location: {hash: ''}, document: {addEventListener() {}, querySelector: () => null, querySelectorAll: () => []}, escapeHtml: esc,
    fmtTime: v => v || '—', badgeClass: b => 'badge b-' + b, short: s => String(s).slice(0, 8), netName: n => n, setTimeout, Date,
    signedInUser: admin ? {role: 'super_admin'} : {role: 'investigator'},
    api: async u => { calls.push(u); const k = Object.keys(responses).find(p => u.startsWith(p)); if (!k) throw new Error('no ' + u); return responses[k]; }};
  vm.runInNewContext(fs.readFileSync(path.join(root, 'dashboards.js'), 'utf8'), ctx);
  return {D: ctx.window.__dashboards.D, calls, ctx};
}
const now = new Date().toISOString();
test('overview distinguishes failed home requests from empty results and keeps network coverage', async () => {
  const {D} = load({'/api/v1/chains': {count: 1, networks: [{name: 'Bitcoin', runtime_status: 'LIVE'}]}});
  const h = await D.overview();
  for (const label of ['Open alerts', 'Open cases', 'Your open tasks']) {
    assert.ok(h.includes(label + '</span><span class="ds-kpi-value">—</span>'));
  }
  assert.match(h, /Alert counts unavailable/);
  assert.match(h, /Recent investigations unavailable/);
  assert.doesNotMatch(h, /No cases yet|Nothing to chart/);
  assert.match(h, /Bitcoin/);
});
test('overview keeps confirmed zero counts when network details are missing', async () => {
  const {D} = load({'/api/v1/home': {open_alerts_by_severity: {}, cases_by_status: {}, recent_cases: [], my_open_tasks: 0},
    '/api/v1/chains': {count: 1}});
  const h = await D.overview();
  assert.equal(h.match(/class="ds-kpi-value">0<\/span>/g)?.length, 3);
  assert.match(h, /No cases yet/);
  assert.match(h, /Nothing to chart/);
  assert.match(h, /Network list unavailable/);
});
test('command centre: investigator sees own counts, never dataset figures', async () => {
  const {D, calls} = load({'/api/v1/home': {open_alerts_by_severity: {high: 2, low: 1}, cases_by_status: {open: 3, closed: 1}, recent_cases: [{id: 'c1', title: '<b>x</b>', status: 'open', priority: 'high', updated_at: now}], my_open_tasks: 4},
    '/api/v1/chains': {count: 37, networks: [{name: 'Bitcoin', runtime_status: 'LIVE'}, {name: 'Ethereum', runtime_status: 'LIVE'}]}});
  const h = await D.overview();
  assert.match(h, /Open alerts.*?>3</s); assert.match(h, /Open cases.*?>3</s); assert.match(h, /Live networks.*?>2</s);
  assert.doesNotMatch(h, /MBAL/); assert.ok(!calls.some(c => c.includes('central-intel')));
  assert.doesNotMatch(h, /<b>x<\/b>/); assert.match(h, /data-dash-case="c1"/);
});
test('command centre: Super Admin sees consolidated dataset tiles', async () => {
  const {D} = load({'/api/v1/home': {}, '/api/v1/chains': {count: 1, networks: []},
    '/api/v1/admin/central-intel/overview': {snapshot: {consolidated_unique_addresses: 11351825, computed_at: now, unique_addresses_by_layer: {unverified: 8239773, research: 2631094, labels: 515127}}}}, true);
  const h = await D.overview();
  assert.match(h, /11,351,825|1,13,51,825/); assert.match(h, /Central intelligence/);
});
test('monitor: severity mix, urgent queue and freshness from alerts and status', async () => {
  const {D} = load({'/api/v1/monitoring/alerts': {items: [{severity: 'critical', status: 'open', title: 'Mixer', network: 'ethereum', address: '0xabc', created_at: now},
    {severity: 'low', status: 'resolved', created_at: now}], counts: {open: 1, resolved: 1}}, '/api/v1/monitoring/status': {last_run_at: now, background_job: true, interval_minutes: 5},
    '/api/v1/workspace/watchlist': {items: [{}, {}]}});
  const h = await D.watchlist();
  assert.match(h, /Monitored wallets.*?>2</s); assert.match(h, /Mixer/); assert.match(h, /every 5 min/); assert.match(h, /1 open \+ in review|open \+ in review/);
  assert.doesNotMatch(h, /href="#alertsCard"/);
});
test('the change against the week before is said only when the list reaches back far enough', async () => {
  const at = d => new Date(Date.now() - d * 864e5).toISOString(), a = (d, id = '"><img src=x>') => ({id, severity: 'high', status: 'open', title: 'x', created_at: at(d)});
  const run = async (items, has_more) => (await load({'/api/v1/monitoring/alerts': {items, has_more, counts: {open: items.length}}, '/api/v1/monitoring/status': {}, '/api/v1/workspace/watchlist': {items: []}}).D.watchlist());
  let h = await run([a(1), a(2), a(3), a(9)], false);
  assert.match(h, /3 new in 7 days, <span class="ds-delta-down">▲ 2<\/span> more than in the 7 before/); assert.match(h, /<button type="button" class="dash-q" data-dash-alert="&quot;/); assert.doesNotMatch(h, /<img/);
  assert.match(await run([a(1), a(9)], true), /as many as|^(?!.*new in 7 days)/s); assert.doesNotMatch(await run([a(1)], true), /new in 7 days/);
});
test('the board filter needs every word, and a filtered board says so', () => {
  const {caseMatches: m, boardHtml} = load({}).ctx.window.__dashboards, r = {id: 'AML-1', title: 'Fake Exchange', subject_address: '0xAbC', network: 'ethereum', priority: 'high', assigned_to: 'Me@x.test', status: 'open'}, f = {text: '', priority: '', mine: false};
  assert.ok(m(r, {...f, text: ' exchange 0xabc '}, '')); assert.ok(!m(r, {...f, text: 'exchange tron'}, '')); assert.ok(!m(r, {...f, priority: 'low'}, '')); assert.ok(m(r, {...f, mine: true}, 'me@x.test')); assert.ok(!m(r, {...f, mine: true}, '')); assert.ok(!m({...r, assigned_to: ''}, {...f, mine: true}, ''));
  assert.match(boardHtml([r], 3), /1 of 3 loaded cases fit the filter/); assert.doesNotMatch(boardHtml([r], 1), /fit the filter/); assert.doesNotMatch(boardHtml([{...r, title: '<img src=x>'}], 1), /<img/);
});
test('cases board groups by status and opens real cases', async () => {
  const {D} = load({'/api/v1/cases': {items: [{id: 'a1', title: 'T', status: 'open', priority: 'medium', updated_at: now}, {id: 'b2', title: 'U', status: 'closed', priority: 'low', updated_at: now}]}});
  const h = await D.cases();
  assert.match(h, /data-dash-case="a1"/); assert.match(h, /Pending review/);
});
test('risk, defi, osint and assistant render from their APIs with empty states', async () => {
  const {D} = load({'/api/v1/intel/screen/queue': {counts: {needs_review: 2, escalated: 1, reviewed: 3, no_finding: 0}}, '/api/v1/intel/sanctions/status': {last_successful_update: {retrieved_at: now, publish_date: '12/18/2026'}, active_addresses: 1068},
    '/api/v1/intel/safe/watches': {items: []}, '/api/v1/osint/domain-watches': {items: [], check_hours: 24}, '/api/v1/home': {recent_cases: []}, '/api/v1/case-ai/status': {enabled: false}});
  const screen = await D.screen();
  assert.match(screen, /Need review.*?>2</s);
  assert.match(screen, /List synced just now/);  // the answer holds a record, not a date: the page showed "List synced —" (production, 2026-12-25)
  assert.match(await D.safe(), /Monitored Safes.*?>0</s);
  assert.match(await D.osint(), /No watched domains yet/);
  const a = await D.assistant(); assert.match(a, /href="#wallet"/); assert.match(a, /AI case summaries are off/); assert.match(a, /Human approval/);
});
test('changes of watched domains are shown with before and after, and a timeline that failed is said', async () => {
  const watch = {id: 'w1', domain: 'a.example', created_at: now, last_checked_at: now}, bad = '"><img src=x>';
  const routes = events => ({'/api/v1/osint/domain-watches/w1/timeline': events && {domain: 'a.example', events}, '/api/v1/osint/domain-watches': {items: [watch, {id: 'w2', domain: bad, created_at: now, last_checked_at: null}], check_hours: 24}});
  const h = await load(routes([{at: now, kind: 'changed', changes: [{field: 'dns', before: {A: ['192.0.2.1'], MX: []}, after: {A: [bad]}}]}, {at: now, kind: 'baseline', changes: [{field: 'registrar', before: null, after: 'x'}]}])).D.osint();
  assert.match(h, /DNS: A 192\.0\.2\.1; MX none → A /); assert.match(h, /first record: registrar/); assert.match(h, /added, first check pending/); assert.doesNotMatch(h, /<img|could not be loaded/);
  assert.match(await load(routes(null)).D.osint(), /changes of 1 domain\(s\) could not be loaded/);
});
test('assistant page, nav link and scripts are wired', () => {
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  assert.match(html, /<section class="page" data-page="assistant">/); assert.match(html, /href="#assistant"/);
  assert.ok(html.indexOf('src="dashboards.js"') > html.indexOf('src="intel.js"'));
  assert.ok(html.indexOf('AMLPRO ASSISTANT') > html.indexOf('AMLPRO CASES') && html.indexOf('AMLPRO ASSISTANT') < html.indexOf('AMLPRO INTELLIGENCE'));
});
test('a page that starts with a form keeps the form above the figures', () => {
  const code = fs.readFileSync(path.join(root, 'dashboards.js'), 'utf8'), html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  const pages = JSON.parse(code.match(/FORM_FIRST = (\[[^\]]+\])/)[1].replace(/'/g, '"'));
  assert.deepEqual(pages, ['overview', 'screen', 'safe', 'osint']);
  for (const page of pages) {
    const section = html.slice(html.indexOf(`data-page="${page}"`)).split('<section class="page"')[0], card = section.slice(section.indexOf('class="card'));
    assert.match(card.slice(0, 2500), /<(input|select|textarea)/, page);
  }
});

test('Monitor offers exact daily counts in UTC, including zero days and data gaps', () => {
  const chart = load({}).ctx.window.__dashboards.stackedDays;
  const day = new Date(Date.now() - 864e5).toISOString().slice(0,10);
  const previous = new Date(Date.now() - 2*864e5).toISOString().slice(0,10);
  const html = chart([{created_at: day+'T01:00:00+03:00', severity:'high'},
    {created_at: previous+'T12:00:00Z', severity:'low'}, {created_at:'bad', severity:'high'},
    {created_at: previous, severity:'<img>'}], 14);
  assert.match(html, /Daily peak 2/);
  assert.ok(html.includes(previous+'</time></th><td>2</td><td>High 1, Low 1'));
  assert.match(html, /2 alert\(s\) omitted/);
  assert.doesNotMatch(html, /<img>/);
  assert.equal((html.match(/scope="row"/g)||[]).length,14);
  assert.match(chart([],14), /Daily peak 0/);
  assert.equal(chart([],14).split("<td>None</td>").length-1,14);
});
test('the case board keeps one height, so the case form below does not jump when cases arrive (S12.20)', async () => {
  const area = h => { const at = h.indexOf('class="dash-case-area"'); assert.ok(at > 0, 'board area'); return h.slice(h.lastIndexOf('<div class="card', at), at); };
  const rows = n => ({items: Array.from({length: n}, (_, i) => ({id: 'case-' + i, title: 'Case ' + i, status: ['open', 'closed'][i % 2], priority: 'low', updated_at: now}))});
  const heads = [];
  for (const responses of [{'/api/v1/cases': rows(0)}, {'/api/v1/cases': rows(3)}, {'/api/v1/cases': rows(40)}, {}]) heads.push(area(await load(responses).D.cases()));
  const src = fs.readFileSync(path.join(root, 'dashboards.js'), 'utf8'), wait = src.match(/const WAIT = \{cases: (panel\(.*\))\};/);
  assert.ok(wait, 'the waiting place of the case board is built with panel()');
  const placeholder = vm.runInNewContext(`const panel = (title, body, cls = '', head = '') => \`<div class="card \${cls}"><div class="ds-panel-head"><h3>\${title}</h3>\${head}</div>\${body}</div>\`; ${wait[1]}`);
  heads.push(area(placeholder));
  assert.equal(new Set(heads).size, 1, 'same panel head in every state and while waiting');
  const css = fs.readFileSync(path.join(root, 'enterprise.css'), 'utf8');
  assert.match(css, /\.dash-case-area\{height:\d+px/); assert.match(css, /\.dash-case-area \.dash-col\{[^}]*overflow-y:auto/);
});
