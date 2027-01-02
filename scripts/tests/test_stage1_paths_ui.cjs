'use strict';
// Final roadmap, stage 1, W03 to W05 on the page: choices, going on, the target note, amounts next to a path, lists of a history, replaced blocks. TEST FIXTURE data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const cut = (s, from, to) => { const a = s.indexOf(from), b = s.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return s.slice(a, b); };
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const table = (h, rows) => h.join('|') + '\n' + rows.map(r => r.join('|')).join('\n');
const intel = read('intel.js');

test('choices list what fits, are escaped, and each has its own button', () => {
  const ctx = {esc, table}; vm.runInNewContext(cut(intel, 'function traceChoicesHtml(', 'function traceResumeHtml('), ctx);
  const html = ctx.traceChoicesHtml({code: 'choose_seed', choices: [{address: '<a>', way: 'received', transfers: [{amount: '5', asset: 'ETH'}]}, {address: 'b', way: 'sent', transfers: [{amount: null, asset: 'X'}]}], choices_left_out: 3}, 'eth');
  assert.match(html, /data-choice="0"/); assert.match(html, /data-choice="1"/); assert.match(html, /&lt;a&gt;/); assert.match(html, /Received 5 ETH/); assert.match(html, /Sent unknown X/); assert.match(html, /3 more are not listed/);
  const coins = ctx.traceChoicesHtml({code: 'choose_asset', choices: [{contract: null, asset: 'ABC', transfers: 4}], choices_left_out: 0}, 'eth');
  assert.match(coins, /The network’s own coin/); assert.match(coins, /4 transfer\(s\) in the start wallet’s history/);
});

function page(answers) {
  const el = {}, said = [], make = id => el[id] ||= {id, value: '', innerHTML: '', disabled: false, listeners: {}, classList: {has: new Set(['hidden']), add(c) { this.has.add(c); }, remove(c) { this.has.delete(c); }},
    addEventListener(k, f) { this.listeners[k] = f; }, querySelectorAll: () => []};
  const sent = [];
  const ctx = {$: make, esc, table, txLink: (n, h) => `[${h}]`, fmtTime: v => v, notify: (...a) => said.push(a), msg: (e, t) => { e.text = t; }, AbortController, Map, Set, Number, G: {}, mergeTrace: () => {}, renderGraph: () => said.push(['drawn']), renderTraceTables: () => {}, highlightPath: () => {},
    api: async (url, o) => { sent.push({body: JSON.parse(o.body), signal: o.signal}); const a = answers.shift(); return a(o); }};
  vm.runInNewContext(cut(intel, 'let traceRun = null;', 'function landedHtml(') + '; this.run = runTrace;', ctx);
  return {ctx, el, said, sent, make};
}
const done = more => async () => ({seed: 's', direction: 'forward', network: 'eth', target: null, resume: null, ...more});

test('a cancelled trace changes nothing and says that the request was sent', async () => {
  const p = page([o => new Promise((ok, no) => o.signal.addEventListener('abort', () => no(new Error('aborted'))))]);
  const run = p.ctx.run({network: 'eth'});
  assert.equal(p.el.trGo.disabled, true); assert.ok(!p.el.trCancel.classList.has.has('hidden'));
  p.el.trCancel.listeners.click(); await run;
  assert.match(p.el.traceMessage.text, /Cancelled\. Nothing on this page changed/); assert.match(p.el.traceMessage.text, /can still count/);
  assert.equal(p.el.trGo.disabled, false); assert.ok(p.el.trCancel.classList.has.has('hidden')); assert.ok(!p.said.some(s => s[0] === 'drawn'));
});

test('a trace that reached a limit offers to go on with the same settings', async () => {
  const p = page([done({resume: {id: 'k1', unopened: 7, until: 'later'}}), done({started_from: {tx_hash: 'h'}})]);
  await p.ctx.run({network: 'eth', seed: 's', max_hops: 3});
  assert.match(p.el.trChoices.innerHTML, /7 wallet\(s\) within these hops were not opened/); assert.match(p.el.trChoices.innerHTML, /uses one more wallet search/);
  p.el.trContinue.listeners.click(); await new Promise(r => setTimeout(r, 5));
  assert.deepEqual(p.sent[1].body, {network: 'eth', seed: 's', max_hops: 3, resume: 'k1'});
  assert.match(p.el.trChoices.innerHTML, /Started from transaction \[h\]: only later transfers are followed/); assert.doesNotMatch(p.el.trChoices.innerHTML, /trContinue/);
});

test('an older answer never replaces a newer trace', async () => {
  let first; const p = page([() => new Promise(ok => { first = ok; }), done({seed: 'new'})]);
  const one = p.ctx.run({network: 'eth'}), two = p.ctx.run({network: 'eth'});
  await two; first({seed: 'old', direction: 'forward'}); await one;
  assert.equal(p.ctx.G.seed, 'new');
});

test('the target note tells a connection from a path and never praises the shorter one', () => {
  const ctx = {esc, short: v => v}; vm.runInNewContext(cut(intel, 'function targetNoteHtml(', 'function renderTraceTables('), ctx);
  assert.match(ctx.targetNoteHtml({target_connection: {reason: 'why <b>', path: ['a', 'b']}}), /Connected, but not by a chain of payments.*why &lt;b&gt;.*a → b/);
  assert.match(ctx.targetNoteHtml({target_shortest: ['a', 'c']}), /records support best.*a → c.*Being short proves nothing/); assert.equal(ctx.targetNoteHtml({}), '');
});

test('the amounts of each rule stand next to the path of that wallet', () => {
  const ctx = {esc, short: v => v, table, document: {}}; ctx.globalThis = ctx; vm.runInNewContext(read('fund-range.js'), ctx);
  const row = {address: 'T', kind: 'passed', at_least: '1', at_most: '5', rules: {fifo: '2', lifo: null, pro_rata: '3'}};
  const html = ctx.fundRange.forWallet({fund_flow: {available: true, assets: [{asset: 'USDT', passed: [row], destinations: [{...row, address: 'other'}]}]}}, 'T');
  assert.match(html, /USDT\|Reached it\|1\|2\|Cannot be given\|3\|5/); assert.equal(html.match(/Reached it/g).length, 1);
  assert.match(ctx.fundRange.forWallet({fund_flow: {available: false, reason: 'Run a forward trace.'}}, 'T'), /Run a forward trace/); assert.match(ctx.fundRange.forWallet({}, 'T'), /in a saved trace/);
});

test('ranked routes on the canvas show every step with its transfers, and a fork names the type', () => {
  const pro = read('flowpro.js'), nodes = new Map(['S', 'A', 'T'].map(n => [n, {id: n, labels: []}])), box = {classList: {remove: () => {}}, innerHTML: '', scrollTo: () => {}, scrollIntoView: () => {}, querySelectorAll: () => []};
  const tx = (from, to, day, hash) => ({key: from + '>' + to, from, to, txs: [{tx_hash: hash, amount: '5', asset: 'ETH', timestamp: `2026-01-0${day}T00:00:00Z`}]});
  const edges = new Map([tx('S', 'A', 1, 'h1'), tx('A', 'T', 2, 'h2'), tx('T', 'S', 3, 'h3')].map(x => [x.key, x]));
  const ctx = {FCP_VERIFIED: new Set(), FC: {seed: 'S', nodes}, fcEdges: () => edges, notify: () => {}, prompt: () => '3', $: () => box, escapeHtml: esc, fcTitle: n => n.id, txLink: (n, h) => `[${h}]`, tNet: () => 'eth', fcAmt: String, fcNum: Number, fmtTime: v => v};
  vm.runInNewContext(cut(pro, 'function fcPathType(', '// ------------------------------------------------------------------ replay in time order') + '; this.rank = fcRankPaths;', ctx);
  ctx.rank('T');
  assert.match(box.innerHTML, /2 path\(s\) on the canvas within 3 hops/); assert.match(box.innerHTML, /\[h1\].*\[h2\]/s); assert.match(box.innerHTML, /\[h3\]/); assert.match(box.innerHTML, /never prove common ownership/);
  assert.equal(ctx.FC.rankedPaths.length, 2);
});

test('each list of a history says what was read, and nothing unknown looks complete', () => {
  const ctx = {}; ctx.globalThis = ctx; vm.runInNewContext(read('history-coverage-ui.js'), ctx);
  const html = ctx.AMLProHistoryCoverage.renderLists({native: {state: 'complete', rows: 3, oldest: null, newest: null}, token: {state: 'partial', from_block: 120, rows: 50}, internal: {state: 'nonsense', rows: 0}});
  assert.match(html, /own coin<\/td><td>Read to its beginning/); assert.match(html, /Only a part was read, back to block 120/); assert.match(html, /inside contract calls<\/td><td>Unknown: the list did not arrive/);
  assert.equal(ctx.AMLProHistoryCoverage.renderLists(undefined), '');
});

function checker(answer) {
  const sent = [], said = [], ctx = {api: async (u, o) => { sent.push(JSON.parse(o.body)); return answer; }, notify: (...a) => said.push(a), Map, Set, Number, Date, JSON};
  ctx.globalThis = ctx; vm.runInNewContext(read('chain-check.js'), ctx); return {...ctx.chainCheck, sent, said};
}
const H = '0x' + 'a'.repeat(64), saved = (more = {}) => ({net: 'ethereum', tx_hash: H, block: 5, timestamp: '2027-01-01T10:00:00Z', retrieved_at: '2027-01-01T10:05:00Z', ...more});

test('only transfers that were young when they were read are asked again, each transaction once', async () => {
  const c = checker({results: [{network: 'ethereum', tx_hash: H, state: 'GONE', block: null, detail: 'd'}], changed: 1, checked_at: 'now'});
  const rows = [saved(), saved({block_hash: 'bad'}), saved({tx_hash: 'old', retrieved_at: '2027-01-03T10:00:00Z'}), saved({tx_hash: 'x', block: null})];
  await c.mark(rows, 'ethereum');
  assert.deepEqual(c.sent, [{items: [{network: 'ethereum', tx_hash: H, block: 5}]}]);
  assert.equal(rows[0].chain_check.state, 'GONE'); assert.equal(rows[1].chain_check.state, 'GONE'); assert.equal(rows[2].chain_check, undefined);
  assert.match(c.said[0][0], /1 saved transaction\(s\) are not where they were read/); assert.match(c.say(rows[0].chain_check), /no longer on the chain/);
  assert.equal(c.say({state: 'MOVED', block: 9}), 'transaction in another block now (block 9)');
});

test('nothing young means no request, and an unchanged or unknown answer marks nothing', async () => {
  const quiet = checker({}); assert.equal((await quiet.mark([saved({retrieved_at: '2027-02-01T00:00:00Z'})], 'ethereum')).asked, 0); assert.equal(quiet.sent.length, 0);
  const c = checker({results: [{network: 'ethereum', tx_hash: H, state: 'UNKNOWN'}], changed: 0}), rows = [saved()];
  await c.mark(rows, 'ethereum'); assert.equal(rows[0].chain_check, undefined); assert.equal(c.said.length, 0);
});

test('a marked transfer is a gap in the evidence, and an alert says that its transfer did not take place', () => {
  const ctx = {Number, Date}; ctx.globalThis = ctx; ctx.chainCheck = {say: () => 'transaction no longer on the chain'};
  vm.runInNewContext(cut(read('flow.js'), 'function fcEvidenceGaps(', 'function fcEdges('), ctx);
  const good = {tx_hash: 'h', source: 's', timestamp: '2027-01-01T00:00:00Z', retrieved_at: '2027-01-01T00:00:00Z', asset: 'ETH', amount: '1'};
  assert.equal(ctx.fcEvidenceGaps(good).length, 0); assert.deepEqual([...ctx.fcEvidenceGaps({...good, chain_check: {state: 'GONE'}})], ['transaction no longer on the chain']);
  const mon = {e: esc, fmtTime: v => v}; vm.runInNewContext(cut(read('monitoring.js'), 'function chainCheckHtml(', 'function confirmationSummary('), mon);
  assert.match(mon.chainCheckHtml({state: 'GONE', checked_at: 't'}), /Changed.*did not take place/); assert.doesNotMatch(mon.chainCheckHtml({state: 'SAME'}), /Changed/); assert.equal(mon.chainCheckHtml(undefined), '');
});
