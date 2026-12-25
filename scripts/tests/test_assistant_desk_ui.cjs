// S12.21.07: the assistant page works on the records of one chosen case. Missing data is said, unknown is never low, and text of a case is only text.
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const root = path.join(__dirname, '..', '..', 'frontend'), read = f => fs.readFileSync(path.join(root, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
function load() {
  const ctx = {console, document: {addEventListener() {}}, signedInUser: {email: 'a@x.test'}, escapeHtml: esc, short: a => String(a), fmtTime: t => 'T' + t, badgeClass: b => 'badge b-' + esc(b),
    addrLink: (n, a) => `<button data-investigate="${esc(a)}">${esc(a)}</button>`, txLink: (n, h) => `<button data-tx="${esc(h)}">${esc(h)}</button>`, caseAiUx: {handoverHtml: h => 'HANDOVER ' + esc(h.case_id)}};
  ctx.globalThis = ctx; vm.createContext(ctx); vm.runInContext(read('riskviz.js'), ctx); vm.runInContext(read('assistantdesk.js'), ctx); return ctx.assistantDesk;
}
const BAD = '"><img src=x onerror=alert(1)>';
const finding = (id, extra = {}) => ({id, title: 'Finding ' + id, why: 'why', confidence: 'medium', confidence_basis: 'sample', evidence_ids: ['E1'], alternative_explanations: [], review: null, ...extra});
const run = (extra = {}) => ({id: 'R1', network: 'bitcoin', address: 'addr1', status: 'ok', created_at: '1', findings: [finding('f1')], evidence: [{id: 'E1', network: 'bitcoin', tx_hash: 'hash1', source: 'source', retrieved_at: '2'}], coverage: {transfers_analysed: 5, complete_history: false}, withheld: [], ...extra});
const data = (extra = {}) => ({case: {id: 'C1', title: 'Case', status: 'in_progress', priority: 'high', notes: [{kind: 'fact'}, {kind: 'fact'}], evidence: [], evidence_files: [], can_edit: true}, links: [], runs: [run()], plan: [], risk: [], ...extra});
const state = (d, tab = 'research') => ({id: 'C1', data: d, error: '', tab});

test('without a chosen case the page asks for one, and an error is shown as an error', () => {
  const D = load();
  assert.match(D.desk(), /Choose an investigation/); assert.equal(D.chosen(), '');
  assert.match(D.deskHtml({id: 'C1', data: null, error: BAD, tab: 'research'}), /message error/); assert.doesNotMatch(D.deskHtml({id: 'C1', data: null, error: BAD, tab: 'research'}), /<img/);
  assert.match(D.deskHtml({id: 'C1', data: null, error: '', tab: 'research'}), /Reading the records/);
});
test('what could not be loaded is said, and is not shown as nothing', () => {
  const D = load(), d = data({links: null, runs: null, plan: null, risk: null});
  const research = D.deskHtml(state(d));
  assert.match(research, /list of linked wallets and transactions could not be loaded/); assert.match(research, /history of assistant runs could not be loaded/); assert.match(research, /suggested checks could not be loaded/);
  assert.match(research, /not known how many findings wait/); assert.doesNotMatch(research, /No wallet, transaction|has not been run|No assistant finding waits/);
  assert.match(D.riskHtml(d), /saved risk assessments could not be loaded/); assert.match(D.reviewHtml(d), /could not be loaded/); assert.match(D.citedHtml(state(d)), /could not be loaded/);
});
test('a wallet without an assessment is not known, not low, and an old one says so', () => {
  const D = load();
  assert.match(D.riskHtml(data()), /risk is not known\. That is not the same as low/);
  const h = D.riskHtml(data({risk: [{link_kind: 'wallet', network: 'bitcoin', subject_id: 'a', history: {items: []}}, {link_kind: 'wallet', network: 'bitcoin', subject_id: 'b', history: {status: 'unavailable', detail: BAD}},
    {link_kind: 'wallet', network: 'bitcoin', subject_id: 'c', history: {items: [{band: 'Medium', score: 30, expired: true, overrides: ['A minimum rule ' + BAD], created_at: '1', methodology_version: 'm',
      factors: [{factor: 'exposure', available: true, contribution: 12, weight: 100, explanation: 'one counterparty'}, {factor: 'behaviour', available: false, contribution: 0, weight: 15, explanation: 'x'}]}]}}]}));
  assert.match(h, /not assessed<\/span> No assessment is saved/); assert.match(h, /history is not available/); assert.match(h, /out of date, assess again/); assert.match(h, /Could not be judged: behaviour/); assert.match(h, /one counterparty/); assert.match(h, /What the score is made of/);
  assert.doesNotMatch(h, /<img/); assert.match(h, /does not calculate a level for a whole case/);
});
test('a failed run and a run without an indicator are not clean results', () => {
  const D = load();
  assert.match(D.researchHtml(data({runs: [run({status: 'provider_failure', status_note: 'The data source failed.', findings: []})]})), /message error">The data source failed/);
  assert.match(D.researchHtml(data({runs: [run({findings: []})]})), /not a clean result/);
  assert.match(D.researchHtml(data({runs: []})), /has not been run in this case/);
});
test('each finding points to its record, with one number in the text and in the list', () => {
  const D = load(), older = run({id: 'R0', findings: [finding('old')]}), d = data({runs: [run({findings: [finding('f1'), finding('f2', {evidence_ids: ['E2', 'E1', 'E9']})], evidence: [{id: 'E1', network: 'bitcoin', tx_hash: 'hash1', source: 'S1'}, {id: 'E2', network: 'bitcoin', tx_hash: 'hash2', source: BAD}]}), older]});
  const text = D.researchHtml(d), side = D.citedHtml(state(d));
  assert.match(text, /Finding f1<\/b> <sup class="mono">\[1\]/); assert.match(text, /Finding f2<\/b> <sup class="mono">\[2\]<\/sup> <sup class="mono">\[1\]/); assert.doesNotMatch(text, /\[3\]|Finding old/);
  assert.equal((side.match(/<li>/g) || []).length, 2); assert.match(side, /For: Finding f1; Finding f2/); assert.doesNotMatch(side, /<img/); assert.match(side, /retrieved at an unknown time/);
  assert.match(D.coverageHtml(state(d)), /5 transfers read, not the full history/);
});
test('a person decides: what waits is counted, decided findings show who and why', () => {
  const D = load(), d = data({runs: [run({findings: [finding('f1'), finding('f2', {review: {decision: 'rejected', by: 'me@x.test', at: '3', reason: BAD}})]})]});
  const h = D.deskHtml(state(d, 'review'));
  assert.match(h, /1 assistant finding waits for a decision/); assert.match(h, /Review <span class="ds-count">1</); assert.match(h, /Decided<\/h3>.*rejected.*me@x\.test/s); assert.doesNotMatch(h, /<img/);
  assert.match(D.deskHtml(state(data({runs: [run({findings: [finding('f1', {review: {decision: 'accepted', by: 'b', at: '3'}})]})]}), 'review')), /No assistant finding waits/);
  assert.match(D.deskHtml(state(data({handover: {case_id: 'C1'}}), 'draft')), /HANDOVER C1/); assert.match(D.deskHtml(state(data(), 'draft')), /audit log keeps that you asked/);
});
test('suggested checks become tasks only for someone who may edit, and case text stays text', () => {
  const D = load(), plan = [{step: 'Do ' + BAD, why: BAD, tool: 'Tasks'}];
  assert.match(D.deskHtml(state(data({plan}))), /data-as-task="0"/); assert.doesNotMatch(D.deskHtml(state(data({plan, case: {...data().case, title: BAD, can_edit: false}}))), /data-as-task|<img/);
});
test('page and scripts are wired: tasks carry the wallet of the case, and nothing starts by itself', () => {
  const html = read('index.html'), dash = read('dashboards.js'), desk = read('assistantdesk.js');
  assert.ok(html.indexOf('src="assistantdesk.js"') > html.indexOf('src="caseworkspace.js"'));
  for (const step of ['Explorer', 'flow', 'Trace', 'Risk', 'case']) assert.match(dash, new RegExp(`'#[a-z]+', '${step}'\\]`));
  assert.match(read('handoff.js'), /handoffUi\.go = go/); assert.doesNotMatch(desk, /investigateWallet\(|openCanvas\(|assistant\/runs`?, ?\{/);
});
