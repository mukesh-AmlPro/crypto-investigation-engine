// S12.13.01/02 hand-over, S12.21.10 command centre, S1.18.02/04 seats and plan change, S12.17.06 samples, S12.10.01 demo. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');

const front = path.join(__dirname, '../../frontend'), read = file => fs.readFileSync(path.join(front, file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = createContext({escapeHtml, fmtTime: v => 'T' + v, table: (h, r) => `<table>${h.join()}${r.flat().join()}</table>`, document: {addEventListener() {}, getElementById: () => null}});
for (const f of ['handoff.js', 'command-centre.js', 'sample-reports.js', 'demo.js']) runInContext(read(f), context);
const evil = '<img src=x onerror=alert(1)>', index = read('index.html');
const safe = html => { assert.doesNotMatch(html, /<img/); assert.doesNotMatch(html, /undefined|NaN|\[object/); return html; };
const same = (a, b) => assert.deepEqual(JSON.parse(JSON.stringify(a)), b);

// every hand-over: from each page, with each subject it can hold, to each other page and back
const {read: subjectOf, plan, barHtml, READ, STEPS} = context.handoffUi;
const A = '0x' + 'aB'.repeat(20), TX = '0x' + 'cD'.repeat(32), scripts = fs.readdirSync(front).filter(f => f.endsWith('.js')).map(read).join('\n');
let done = 0;
for (const [page, places] of Object.entries(READ)) {
  assert.ok(index.includes(`data-page="${page}"`), page);
  for (const [kind, net, ref] of places) for (const real of kind === 'auto' ? ['wallet', 'transaction'] : [kind]) {
    const subject = subjectOf(page, id => ({[net]: 'polygon', [ref]: real === 'wallet' ? A : TX}[id]));
    same(subject, {kind: real, network: 'polygon', ref: real === 'wallet' ? A : TX});
    for (const [label, to] of STEPS[real]) {
      const p = plan(subject, label);
      if (!to) { assert.equal(p, null); continue; }
      for (const id of Object.keys(p.fields)) assert.ok(index.includes(`id="${id}"`) || scripts.includes(`id="${id}"`), id);
      assert.ok(Object.values(p.fields).includes('polygon'));
      assert.ok(Object.values(p.fields).some(v => v.includes(subject.ref)));
      const arrived = subjectOf(p.page, id => p.fields[id]);
      if (real === 'transaction' && to === 'cases') assert.equal(arrived, null); else same(arrived, JSON.parse(JSON.stringify(subject)));
      done++;
    }
  }
}
assert.ok(done >= 40, String(done));
assert.equal(subjectOf('wallet', () => ''), null);
assert.equal(subjectOf('wallet', id => id === 'walletAddress' ? A : ''), null);
assert.equal(subjectOf('settings', () => A), null);
assert.equal(plan({kind: 'transaction', network: 'x', ref: TX}, 'Monitor'), null);

const known = {alerts: {open: 2, items: [{title: evil}]}, screening: {created_at: '2026-01-02T', status: evil, complete: false}, watched_since: '2026-01-01T', cases: {count: 7, items: [{id: '"' + evil, title: evil, status: 'in_progress'}]}, saved_investigations: 1, note: evil};
const wallet = {kind: 'wallet', network: evil, ref: evil};
let html = safe(barHtml(wallet, 'wallet', known));
for (const text of [/2 open alerts/, /\(not complete\)/, /Watched since 2026-01-01/, /6 more cases/, /1 saved investigation</, /data-handoff="Explorer" aria-current="page" disabled/]) assert.match(html, text);
assert.match(barHtml(wallet, 'wallet', {...known, alerts: {open: 0, items: []}, screening: null, watched_since: null, cases: {count: 0, items: []}, saved_investigations: 0}), /Nothing recorded by you yet/);
html = safe(barHtml(wallet, 'wallet', null, evil));
assert.match(html, /so it is unknown/); assert.doesNotMatch(html, /Nothing recorded/);
assert.match(barHtml({kind: 'transaction', network: 'x', ref: TX}, 'flow', null), /disabled title="A transaction cannot be watched/);

// command centre: a part that failed is unknown, never fine
const area = {key: 'x', title: evil, links: [{page: 'control', element: 'a"b', label: evil}], available: true, figures: [{name: evil, value: 0}, {name: 'Last', value: null}, {name: 'Seats', value: evil}], attention: []};
html = safe(context.commandCentreHtml({attention_count: 1, areas: [area, {...area, available: false, figures: [], attention: ['state is unknown']}], note: evil}));
for (const text of [/1 point need/, /<b>0<\/b>/, /<b>none<\/b>/, /b-bad">Unknown/, /a&quot;b|a&#34;b/]) assert.match(html, text);
assert.match(context.commandCentreHtml({attention_count: 0, areas: [area], note: ''}), /in the parts below/);

// seats
const seats = {seats: null, used: 1, free: null, over: false, history: [], note: evil};
assert.match(safe(context.seatsHtml(seats)), /No limit\. 1 active investigator\./);
html = safe(context.seatsHtml({...seats, seats: 1, used: 3, free: 0, over: true, history: [{set_at: 't', seats: null, set_by: evil}]}));
for (const text of [/3 of 1/, /2 more active than seats\. Nobody was switched off/, /no limit/]) assert.match(html, text);

// plan change
const u = {used: 3, running: 1, left_after: 0, limit_after: 2}, change = {change: 'downgrade', email: 'a@example.test', from: 'pro', to: 'free', usage: {wallet_searches: u, transaction_searches: {...u, running: 0}}, downloads_after: false, what_happens: {limits: 'L.', running: 'R.', kept: 'K.'}, history: [{at: '2026-01-02T', from: 'free', to: 'pro'}]};
let text = context.planChangeText(change);
for (const part of [/Downgrade a@example\.test from PRO to FREE: not saved yet/, /3 used, 0 left .*limit 2\), 1 running now/, /Downloads: stopped at once/, /Last change: 2026-01-02, free to pro/]) assert.match(text, part);
assert.match(context.planChangeText({...change, change: 'upgrade', downloads_after: true, history: []}), /^Upgrade[\s\S]*allowed[\s\S]*No earlier change/);
assert.match(context.planChangeText({...change, change: 'none'}), /already has the FREE plan/);
safe(context.planHistoryHtml({items: [{at: evil, from: evil, to: evil}], what_happens: {a: evil}}));
assert.match(context.planHistoryHtml({items: [], what_happens: {}}), /No change is recorded/);

// samples: only plain file names of the folder become links
const real = JSON.parse(read('samples/index.json'));
html = safe(context.sampleReportsHtml(real));
assert.equal((html.match(/href="\/dashboard\/samples\//g) || []).length, 8);
html = safe(context.sampleReportsHtml({notice: evil, built_on: evil, samples: [{title: evil, summary: evil, files: [{file: '../x.pdf', kind: evil, bytes: 1}, {file: 'javascript:alert(1)', kind: 'pdf', bytes: 1}]}]}));
assert.doesNotMatch(html, /href=/);

// demo: every step has one good answer, no step is skipped, a wrong answer can be changed, nothing hostile gets through
const {STEPS: steps, start, act, html: demo} = context.demoCase;
assert.equal(steps.length, 6);
for (const s of steps) { assert.equal(s.choices.filter(c => c.good).length, 1); for (const c of s.choices) assert.ok(c.say.length > 20); }
let state = start();
same(act(state, 'next'), {step: 0, answers: [null, null, null, null, null, null]});
same(act(act(state, 'answer', 99), 'back'), {step: 0, answers: [null, null, null, null, null, null]});
for (const s of steps) {
  assert.match(safe(demo(state)), /DEMO, NOT A REAL CASE/); assert.match(demo(state), /data-demo="next" disabled/);
  const wrong = s.choices.findIndex(c => !c.good);
  state = act(state, 'answer', wrong); assert.match(demo(state), /Think again/);
  if (s !== steps[0]) { state = act(state, 'answer', s.choices.findIndex(c => c.good)); assert.match(demo(state), /Good choice/); }
  state = act(state, 'next');
}
html = safe(demo(state));
assert.match(html, /DEMO, NOT A REAL CASE/); assert.match(html, /in 5 of 6 steps/); assert.match(html, /you chose:/); assert.match(html, /samples\/approval-phishing\.pdf/);
assert.equal(act(state, 'next').step, 6); assert.equal(act(state, 'back').step, 5); same(act(state, 'again'), {step: 0, answers: [null, null, null, null, null, null]});
// the demo tells the same story as the sample report
const sample = read('samples/approval-phishing.json');
for (const amount of ['2.50 ETH', '2.38 ETH', '1.80 ETH', '0.56 ETH']) { assert.ok(sample.includes(amount), amount); assert.ok(read('demo.js').includes(amount), amount); }

for (const f of ['handoff.js', 'command-centre.js']) assert.equal(index.split(`src="${f}"`).length, 2, f);
// the Risk overview asked for a queue state that the server refuses, so its counts never loaded
for (const m of read('dashboards.js').matchAll(/screen\/queue\?state=(\w+)/g)) assert.ok(['open', 'reviewed', 'all'].includes(m[1]), m[1]);
