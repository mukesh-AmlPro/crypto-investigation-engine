'use strict';
// S7.21.14: the result of a screening on the page, and its download. All data is TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '../../frontend', name), 'utf8');
const SID = '0123abcd-0000-4000-8000-000000000001';

function load(extra = {}) {
  const ctx = {escapeHtml: s => String(s), ...extra};
  vm.createContext(ctx);
  for (const f of ['screening-report.js', 'screening-check.js']) vm.runInContext(read(f), ctx);
  return ctx;
}

const row = (category, level, share, usd, entities = []) => ({category, title: category, level, shade: 0, share_pct: share, share_text: share ? `${share}%` : 'under 0.01%', usd, transfers: 2, counterparties: 1, transactions: ['ab'.repeat(32)], entities, people: [{address: 'T<p>', name: null, way: 'in', usd, share_text: 'x%', transactions: ['ab'.repeat(32)]}]});
const shared = {lead: {title: 'Lead <b>title</b>', text: 'Lead text.'}, next_step: {when: 'Before sending', title: 'Hold it', actions: ['First <u>step</u>.', 'Second step.'], situation: 'flagged', escalation: 'Analyst path.'}, title: 'TRON wallet / <img src=x>', links: [{text: 'Open entry', url: 'https://example.test/1'}, {text: 'Bad', url: 'javascript:alert(1)'}],
  figures: [{name: 'Sanctions list', value: 'No exact match', note: 'edition'}], dates: [{at: '2025-11-04T10:00:00', level: 'high', text: 'Frozen', url: null}], checked: [{name: 'Two-hop check', state: 'Not requested', done: false, detail: 'Not asked for.'}], sources: 'A source.', disclaimer: 'Triage only.', score_method: 'risk-x', purpose: 'general', network: 'tron', primary: [{level: 'high', title: 'Main finding', text: 'With <b>evidence</b>.'}], identity: [{name: 'Entity', value: '<img src=y>'}], cards: [{name: 'Received', value: '$1,800', note: 'reviewed sample'}],
  statuses: [{name: 'Sanctions screening', status: 'No match in checked sources', tone: 'named', detail: 'edition'}, {name: 'Indirect exposure', status: 'Not assessed', tone: 'unknown', detail: 'direct only'}, {name: 'Data coverage', status: 'Partial coverage', tone: 'medium', detail: 'x'}], explained: ['What it means.']};
function check(change = {}) {
  return {...shared, score: 82, band: 'High', rating: {state: 'partial', base: 40, minimum: {points: 82, rule: 'rule of the model'}}, why: {title: 'Why the score is 82', text: 'Because.'}, firmness: null, previous: null, address: 'T1', sample: {from: '2026-01-01T00:00:00', to: '2026-02-01T00:00:00', complete: false}, p2p: [{question: 'Listed?', answer: 'No match', detail: 'x', level: 'unknown'}], behaviour: [], cohort: null, findings: [],
    factors: [{factor: 'exposure', points: 12, explanation: '<b>one</b>'}], score_parts: [{factor: 'exposure', weight: 20, score: 60, contribution: 12, available: true}, {factor: 'sanctions', weight: 25, score: null, contribution: null, available: false}],
    exposure: {basis: 'value', transfers: 3, all: [row('mixer', 'high', 18, 1800), row('unknown', 'unknown', 60, 6000), row('exchange', 'service', 0, 0.28, [{name: '<i>Shop</i>'}])], incoming: [row('mixer', 'high', 30, 1800)], outgoing: [row('exchange', 'service', 0, 0.28)], assets: [{asset: 'USDT', contract: 'T<c>', identity: 'unverified', received: '5', sent: '0', usd: null}],
      words: {title: 'Direct exposure by transfer value', incoming: '30% mixer-linked', outgoing: 'under 0.01% exchange', both: 'Both directions: 40% labelled'}, basis_note: 'Shares go by value.', note: 'Unlabelled is no sign of low risk.', risky_means: 'Flagged covers: mixer.'},
    reconciliation: {text: '3 transactions hold 3 transfers.'}, now_past: [{title: 'OFAC SDN List', now: ['No exact match.'], before: ['–'], contract: null}],
    safety: {fake_tokens: [{asset: 'USDT', text: 'Not listed.', contract: 'T<c>'}], fake_token_count: 1, lookalikes: [], lookalike_count: 0, network_note: null}, ...change};
}

test('the result shows the score, the main findings, what to do next, the ring in three views, cards and checks', () => {
  const html = load().screeningCheck.html({address: 'T1', screening_id: SID, check: check()});
  assert.match(html, /aria-label="Model score 82 of 100, High"/);
  assert.match(html, /<strong>High<\/strong><small>Partial coverage/);
  assert.match(html, /Main finding/);
  assert.match(html, /WHAT SHOULD I DO NEXT\?[\s\S]*Hold it[\s\S]*Before sending[\s\S]*<ol><li>[\s\S]*Second step\./);
  for (const v of ['all', 'incoming', 'outgoing']) assert.match(html, new RegExp(`data-sck-view="${v}"`));
  assert.match(html, /data-sck-panel="all">/);                                   // the overall view is open, the others wait
  assert.match(html, /data-sck-panel="incoming" hidden>/);
  assert.match(html, /\$7\.80K|\$7,800/);                                       // the middle of the ring is the sum of the view
  assert.match(html, /under 0\.01%/);                                           // 28 cents of thousands is not "0%"
  assert.match(html, /sck-q-named"><i aria-hidden="true">✓/);
  assert.equal((html.match(/✓/g) || []).length, 1);                             // only the finished check has the tick
  assert.match(html, /sck-t-not-requested">Not requested/);
  assert.match(html, /Copies of known tokens \(1\)/);
  assert.match(html, /04 Nov 2025/);
  assert.match(html, /data-sck-graph="T1" data-net="tron"/);
  assert.ok(html.indexOf('Quick report (PDF)') < html.indexOf('PRIMARY RESULT'), 'the download stands beside the result');
  assert.ok(!html.includes('<img') && !html.includes('<b>one</b>') && !html.includes('<b>evidence') && !html.includes('<u>step') && !html.includes('T<c>') && !html.includes('T<p>') && !html.includes('<i>Shop') && !html.includes('href="javascript'));
});

test('a part of the ring is exactly as large as its share and never made wider', () => {
  const {slices} = load().screeningCheck, turn = d => { const [x1, y1, x2, y2] = [...d.matchAll(/-?\d+\.\d+ -?\d+\.\d+/g)].flatMap(m => m[0].split(' ').map(Number)); return [x1, y1, x2, y2]; };
  const parts = slices([{share_pct: 75}, {share_pct: 25}, {share_pct: 0}]);
  assert.equal(parts.length, 2);                                                // nothing is drawn for a share of zero
  assert.deepEqual(turn(parts[0].d), [100, 16, 16, 100]);                       // three quarters end on the left
  assert.match(parts[0].d, / 0 1 1 /);
  assert.deepEqual(turn(parts[1].d), [16, 100, 100, 16]);
  const thin = turn(slices([{share_pct: 99.99}, {share_pct: 0.01}])[1].d);
  assert.ok(Math.hypot(thin[0] - thin[2], thin[1] - thin[3]) < 0.1);
  assert.equal(slices([{share_pct: 100}]).length, 1);
  assert.equal(slices([]).length, 0);
});

test('without a score there is a dash and no colour of a good result', () => {
  const ui = load().screeningCheck, c = check({score: null, band: 'Insufficient data', rating: {state: 'insufficient', base: null, minimum: null}});
  const html = ui.html({address: 'x', screening_id: SID, check: c});
  assert.match(html, /sck-hero sck-none/);
  assert.match(html, /No score: too little is known/);
  assert.match(html, /Insufficient data/);
  assert.doesNotMatch(html, /sck-g1|sck-low/);
  assert.match(ui.chip(c), /No score/);
  assert.equal(ui.chip(null), '');
  assert.equal(ui.html({address: 'x'}), '');
});

test('nothing measured is not shown as zero percent', () => {
  const c = check();
  c.exposure = {...c.exposure, transfers: 0, all: [], incoming: [], outgoing: [], basis_note: 'No transfer with another address was available.'};
  const html = load().screeningCheck.html({address: 'x', screening_id: SID, check: c});
  assert.doesNotMatch(html, /Exposure figures|sck-ring|>0%/);
  assert.match(html, /No transfer with another address was available/);
});

test('a transaction keeps the payment date apart from the day of the screening', () => {
  const c = {...shared, score: 95, band: 'Critical', rating: {state: 'complete', base: 95, minimum: null}, unknowns: ['Not traced.'], parties: [{address: 'A', roles: ['sender'], name: null, category: 'Mixer', level: 'high', then: ['USDT freeze came later'], now: ['USDT frozen']}],
    transfers: [{from: 'A', to: null, asset: 'BTC', amount: null, usd: null}], signals: [{points: 95, title: 'Sanctioned party', text: 'x', source: 'y', effect: 'Decides the score'}]};
  const html = load({addrLink: (n, a) => `[${n}:${a}]`}).screeningCheck.transaction(c, SID, 'bitcoin', 'ab');
  assert.match(html, /On the payment date<\/th><th>At screening/);
  assert.match(html, /\[bitcoin:A\]/);
  assert.match(html, /unknown BTC/);
  assert.match(html, /Decides the score/);
  assert.match(html, /data-kind="transaction"/);
});

test('the buttons fetch the saved report and show the answer of the server', async () => {
  const calls = [], say = {textContent: ''};
  let fail = false;
  const ctx = load({downloadGet: async (url, name) => { calls.push([url, name]); if (fail) throw new Error('Downloads are part of the Pro plan.'); }});
  const button = {dataset: {sck: 'pdf', kind: 'deposit', id: SID}, disabled: false, closest: () => ({querySelector: () => say})};
  await ctx.screeningCheck.save(button);
  assert.deepEqual(calls[0], [`/api/v1/intel/screen/report/deposit/${SID}?format=pdf`, 'amlpro-quick-deposit-0123abcd.pdf']);
  assert.match(say.textContent, /audit log/);
  fail = true;
  await ctx.screeningCheck.save(button);
  assert.match(say.textContent, /Pro plan/);
  assert.equal(button.disabled, false);
  await ctx.screeningCheck.save({...button, dataset: {...button.dataset, id: '../x'}});
  assert.equal(calls.length, 2);
  assert.match(ctx.screeningCheck.html({address: 'x', check: check()}), /could not be saved, so there is no report/);
});

test('the Advanced report collects once for the saved screening, then downloads, and offers its files', async () => {
  const calls = [], say = {textContent: ''}, more = {innerHTML: ''}, box = {querySelector: q => q === '.sck-more' ? more : say};
  const ctx = load({api: async (url, o) => { calls.push([o.method, url]); return {version: 1, parts: {trace: 'Partial', forensic: 'Completed', company: 'Not available'}}; }, downloadGet: async (url, name) => { calls.push([url, name]); }});
  const button = {dataset: {sckAdv: '1', kind: 'address', id: SID}, disabled: false, closest: () => box};
  await ctx.screeningCheck.advancedReport(button);
  assert.deepEqual(calls, [['POST', `/api/v1/intel/screen/advanced/address/${SID}`], [`/api/v1/intel/screen/report/address/${SID}?format=pdf&product=advanced`, 'amlpro-advanced-address-0123abcd.pdf']]);
  assert.match(say.textContent, /2 parts are incomplete or not available, and the report says which/);
  for (const f of ['transactions', 'counterparties', 'evidence', 'graphml', 'svg', 'package']) assert.match(more.innerHTML, new RegExp(`data-sck="${f}" data-product="advanced"`));
  const refused = load({api: async () => { throw new Error('The Advanced Investigation Report is not part of your access.'); }, downloadGet: async () => { throw new Error('must not be asked'); }});
  await refused.screeningCheck.advancedReport(button);
  assert.match(say.textContent, /not part of your access/);
  assert.equal(button.disabled, false);
  assert.equal(ctx.screeningReport.reportPath('address', SID, 'package'), null);      // the files of the Advanced report do not exist for the Quick one
});

// ------------------------------------------------------------------ the public page that checks a report
function verifyPage(answers, hash = '') {
  const el = {}, on = {}, asked = [];
  const ctx = {TextDecoder, Uint8Array, crypto: globalThis.crypto, location: {hash}, window: {addEventListener() {}}, document: {getElementById: id => el[id] = el[id] || {style: {}, value: '', files: [], addEventListener: (k, f) => { on[id] = f; }}},
    fetch: async (url, o) => { asked.push([url, o]); const a = answers[url.split('/').slice(4, 5)[0]] || {status: 404, body: {detail: 'No record.'}}; return {ok: a.status === 200, json: async () => a.body}; }};
  vm.createContext(ctx); vm.runInContext(read('verify-report.js'), ctx);
  return {el, on, asked};
}
const settle = () => new Promise(r => setTimeout(r, 30));
const known = {status: 200, body: {product: 'Quick Screening Report', report_id: 'QSR-0123456789AB', issued_at: '2027-01-03T10:00:00+00:00', signature_valid: true, newer_version: true, note: 'It is no statement about the findings.'}};

test('the code of a report opens its check, and a wrong number is not sent', async () => {
  const page = verifyPage({'issued-report': known}, '#QSR-0123456789AB');
  await settle();
  assert.equal(page.asked.at(-1)[0], '/api/v1/public/issued-report/QSR-0123456789AB');
  assert.match(page.el.vNumberMsg.textContent, /issued the Quick Screening Report QSR-0123456789AB on 2027-01-03 10:00 UTC.*signature is valid.*newer version/s);
  page.el.vNumber.value = '../admin'; const before = page.asked.length; page.on.vForm({preventDefault() {}}); await settle();
  assert.equal(page.asked.length, before);
  assert.match(page.el.vNumberMsg.className, /err/);
});

test('of a PDF only the fingerprint is sent, and a changed file is not genuine', async () => {
  const page = verifyPage({'report-keys': {status: 200, body: {keys: [], note: 'none'}}, 'issued-file': known});
  page.el.vFile.files = [{name: 'r.pdf', type: 'application/pdf', size: 3, arrayBuffer: async () => new TextEncoder().encode('abc').buffer}];
  await page.on.vFile(); await settle();
  const [url, options] = page.asked.at(-1);
  assert.equal(url, '/api/v1/public/issued-file/ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
  assert.equal(options.body, undefined);
  assert.match(page.el.vMsg.textContent, /Genuine and unchanged/);
  const other = verifyPage({});
  other.el.vFile.files = page.el.vFile.files; await other.on.vFile(); await settle();
  assert.match(other.el.vMsg.className, /err/);
  assert.equal(other.el.vMsg.textContent, 'No record.');
});
