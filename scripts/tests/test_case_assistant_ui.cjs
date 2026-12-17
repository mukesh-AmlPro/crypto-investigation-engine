'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const source = readFileSync(join(__dirname, '../../frontend/caseassistant.js'), 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const ETH = '0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed';
const TX = '0x' + 'a1'.repeat(32);

function run(overrides = {}) {
  return Object.assign({ id: 'AR-1', network: 'ethereum', address: ETH, status: 'ok', status_note: '', created_by: 'a@x', created_at: '2026-12-10T10:00:00Z',
    engine: 'Rules-based assistant (deterministic rules, no generative AI)', retrieved_at: '2026-12-10T10:00:00Z', result_sha256: 'f'.repeat(64),
    coverage: { transfers_analysed: 12, complete_history: false }, withheld: [{ id: 'F-x', title: 'Ghost <i>' }],
    evidence: [{ id: 'E1', network: 'ethereum', tx_hash: TX, source: 'Blockscout' }],
    findings: [{ id: 'F-dust', title: 'Dust <script>', why: 'tiny', rule: 'r', confidence: 'Low', confidence_basis: 'b',
      alternative_explanations: ['Airdrop'], data_gaps: [], evidence_ids: ['E1'], review: null }] }, overrides);
}

function workspace(replies = []) {
  const elements = new Map();
  const calls = [];
  const notes = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, { value: '', innerHTML: '', textContent: '', disabled: false, addEventListener() {} });
    return elements.get(id);
  };
  const context = { $: element, escapeHtml, document: { addEventListener() {} }, CSS: { escape: s => s },
    table: (h, rows) => `<table>${h.join('|')}${rows.map(r => r.join('|')).join('')}</table>`,
    txLink: (n, h) => `<tx ${h}>`, netName: n => n, fmtTime: v => v, notify: (t, k) => notes.push([t, k]),
    selectedCaseId: 'AML-1', openCase: async () => {},
    api: async (path, options) => { calls.push([path, options && JSON.parse(options.body)]); const r = replies.shift(); if (r instanceof Error) throw r; return r; } };
  runInNewContext(source, context);
  return { context, element, calls, notes };
}

test('pending run shows escaped findings, evidence, engine label and review controls', () => {
  const { context } = workspace();
  const html = context.caseAssistant.runHtml(run());
  assert.doesNotMatch(html, /<script>|<i>/);
  assert.match(html, /Dust &lt;script&gt;/);
  assert.match(html, /no generative AI/);
  assert.match(html, new RegExp(`E1 <tx ${TX}>`));
  assert.match(html, /value="accept" data-ca-finding="F-dust"/);
  assert.match(html, /data-ca-save="AR-1"/);
  assert.match(html, /sample, not full history/);
  assert.match(html, /1 statement\(s\) withheld/);
});

test('provider failure and reviewed findings show no review controls', () => {
  const { context } = workspace();
  const failed = context.caseAssistant.runHtml(run({ status: 'provider_failure', status_note: 'The data source failed. This is not a clean result.', findings: [] }));
  assert.match(failed, /not a clean result/);
  assert.doesNotMatch(failed, /data-ca-save/);
  const done = context.caseAssistant.runHtml(run({ findings: [{ ...run().findings[0], review: { decision: 'rejected', reason: 'payroll <b>', by: 'a@x', at: 't' } }] }));
  assert.match(done, /REJECTED/);
  assert.match(done, /payroll &lt;b&gt;/);
  assert.doesNotMatch(done, /data-ca-save|type="radio"/);
});

test('save sends accepted IDs and reasoned rejections only', async () => {
  const { context, calls, notes } = workspace([{ notes_added: 1, evidence_added: 1 }]);
  const radios = [{ dataset: { caFinding: 'F-dust' }, value: 'accept' }, { dataset: { caFinding: 'F-split' }, value: 'reject' }];
  const box = { querySelectorAll: () => radios, querySelector: () => ({ value: '  Known payroll  ' }) };
  context.document.querySelector = () => box;
  await context.caseAssistant.save('AR-1');
  assert.deepEqual(calls[0], ['/api/v1/cases/AML-1/assistant/runs/AR-1/review', { accept: ['F-dust'], reject: [{ id: 'F-split', reason: 'Known payroll' }] }]);
  assert.match(notes[0][0], /1 finding\(s\) added/);
});

test('a rejection without a reason is refused locally', async () => {
  const { context, calls, notes } = workspace();
  const box = { querySelectorAll: () => [{ dataset: { caFinding: 'F-dust' }, value: 'reject' }], querySelector: () => ({ value: 'no' }) };
  context.document.querySelector = () => box;
  await context.caseAssistant.save('AR-1');
  assert.equal(calls.length, 0);
  assert.equal(notes[0][1], 'error');
});

test('load lists subject and linked wallets once and disables run without wallets', async () => {
  const { context, element } = workspace([{ can_edit: true, network: 'ethereum', subject_address: ETH },
    { items: [{ kind: 'wallet', network: 'ethereum', reference: ETH.toUpperCase().replace('0X', '0x') }, { kind: 'wallet', network: 'polygon', reference: ETH }] },
    { items: [] }]);
  await context.caseAssistant.load('AML-1');
  assert.equal((element('caWallet').innerHTML.match(/<option/g) || []).length, 2);
  assert.match(element('caOut').innerHTML, /has not been run/);
  const second = workspace([{ can_edit: true }, { items: [] }, { items: [] }]);
  await second.context.caseAssistant.load('AML-1');
  assert.equal(second.element('caRun').disabled, true);
});


test('unified case timeline sorts returned records by their actual timestamps across sources', () => {
  const { context } = workspace();
  const items = context.caseAssistant.caseTimelineItems({
    events:[
      {event_type:'case_created',actor:'analyst',created_at:'2026-12-01T10:00:00Z',details:{}},
      {event_type:'decision_recorded',actor:'reviewer',created_at:'2026-12-01T12:00:00Z',details:{decision:'Monitor'}},
      {event_type:'note_added',actor:'analyst',created_at:'2026-12-01T10:10:00Z',details:{}},
    ],
    notes:[{kind:'fact',author:'analyst',created_at:'2026-12-01T11:00:00Z',body:'Observed fact'}],
    evidence:[{evidence_type:'url',label:'Public source',created_by:'analyst',created_at:'2026-12-01T10:30:00Z'}],
    evidence_files:[{original_filename:'report.txt',uploaded_by:'analyst',uploaded_at:'2026-12-01T10:40:00Z',sha256:'f'.repeat(64)}],
  }, {items:[{kind:'transaction',network:'ethereum',reference:TX,added_by:'analyst',added_at:'2026-12-01T10:50:00Z'}]},
  {items:[{id:'AR-1',status:'ok',created_by:'analyst',created_at:'2026-12-01T10:05:00Z',result_sha256:'a'.repeat(64),network:'ethereum',address:ETH,findings:[]}]}, []);
  const dated = items.filter(x=>x.epoch !== null);
  assert.equal(dated.length, 7, 'all seven records with valid ISO timestamps must be classified as dated');
  assert.ok(dated.every(x => Number.isFinite(x.epoch) && x.epoch === Date.parse(x.at)));
  const sortedTimes = dated.map(x=>x.at);
  assert.equal(sortedTimes.join('|'), [...sortedTimes].sort((a,b)=>Date.parse(a)-Date.parse(b)).join('|'));
  assert.ok(items.some(x=>x.title==='Analyst decision recorded'));
  assert.ok(items.some(x=>x.kind==='Finding' && x.title==='Finding · Verified fact'));
  assert.ok(items.some(x=>x.provenance==='Case assistant runs API · case_assistant_runs'));
});

test('linked alerts contribute only returned alert and provider transfer timestamps', () => {
  const { context } = workspace();
  const items = context.caseAssistant.caseTimelineItems({
    events:[{event_type:'case_created',actor:'analyst',created_at:'2026-12-01T10:00:00Z',details:{from_alert:'AL-1'}}]
  }, {items:[]}, {items:[]}, [{id:'AL-1',alert:{id:'AL-1',title:'Incoming transfer',severity:'high',network:'ethereum',
    tx_hash:TX,created_at:'2026-12-01T10:20:00Z',details:{timestamp:'2026-12-01T10:15:00Z',source:'public provider'}}}]);
  assert.ok(items.some(x=>x.title==='Alert raised · high · Incoming transfer' && x.at==='2026-12-01T10:20:00Z'));
  assert.ok(items.some(x=>x.title==='Provider-reported transfer timestamp linked by alert' && x.at==='2026-12-01T10:15:00Z'));
  assert.ok(items.some(x=>x.provenance.includes('public provider')));
});

test('transaction and external references use attachment time and disclose missing source time', () => {
  const { context } = workspace();
  const items = context.caseAssistant.caseTimelineItems({
    evidence:[{evidence_type:'osint_url',label:'Domain record',created_by:'analyst',created_at:'2026-12-01T10:00:00Z'}]
  }, {items:[{kind:'transaction',network:'ethereum',reference:TX,added_by:'analyst',added_at:'2026-12-01T10:10:00Z'}]}, {items:[]}, []);
  const tx = items.find(x=>x.kind==='Chain reference');
  assert.equal(tx.at,'2026-12-01T10:10:00Z');
  assert.match(tx.detail,/chain occurrence time is unavailable/);
  assert.ok(items.some(x=>x.title.includes('External/OSINT reference attached')));
  const html=context.caseAssistant.caseTimelineHtml(items);
  assert.match(html,/OSINT lookup results are not persisted/);
  assert.match(html,/Transaction references use the case-link timestamp/);
});

test('records without valid timestamps remain explicitly unordered after dated events', () => {
  const { context } = workspace();
  const items = context.caseAssistant.caseTimelineItems({
    notes:[{kind:'note',author:'analyst',body:'No time on this record'}],
    events:[{event_type:'case_created',actor:'analyst',created_at:'2026-12-01T10:00:00Z',details:{}}],
  }, {items:[]}, {items:[]}, []);
  assert.equal(items[0].epoch, Date.parse('2026-12-01T10:00:00Z'), 'the valid event timestamp must parse');
  assert.equal(items.at(-1).epoch,null, 'the missing timestamp must remain explicitly unordered');
  const html=context.caseAssistant.caseTimelineHtml(items);
  assert.match(html,/Timestamp unavailable · ordering unknown/);
  assert.match(html,/Records without a valid timestamp are listed after dated records/);
});

test('analyst decision, finding text, and source metadata are escaped in timeline markup', () => {
  const { context } = workspace();
  const items = context.caseAssistant.caseTimelineItems({
    events:[{event_type:'decision_recorded',actor:'reviewer <script>',created_at:'2026-12-01T10:00:00Z',details:{decision:'<b>Monitor</b>'}}],
    notes:[{kind:'conclusion',author:'analyst',created_at:'2026-12-01T10:05:00Z',body:'<img src=x onerror=alert(1)>'}],
  }, {items:[]}, {items:[]}, []);
  const html=context.caseAssistant.caseTimelineHtml(items);
  assert.match(html,/&lt;script&gt;/);
  assert.match(html,/&lt;b&gt;Monitor&lt;\/b&gt;/);
  assert.match(html,/&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(html,/<script>|<img src=x/);
});

test('partial source failures and empty timelines are visible without fabricating records', () => {
  const { context } = workspace();
  const html=context.caseAssistant.caseTimelineHtml([], {linksUnavailable:true,runsUnavailable:true,alertsUnavailable:true});
  assert.match(html,/No case-linked timeline records were returned/);
  assert.match(html,/Case links are temporarily unavailable/);
  assert.match(html,/Assistant run history is temporarily unavailable/);
  assert.match(html,/One or more linked alert records could not be retrieved/);
});


test('load fetches only the alert IDs referenced by case activity and merges returned alert timestamps', async () => {
  const { context, element, calls } = workspace([
    {can_edit:true,network:'ethereum',subject_address:ETH,events:[{details:{from_alert:'AL-1'}}]},
    {items:[{kind:'transaction',network:'ethereum',reference:TX,added_at:'2026-12-01T10:10:00Z'}]},
    {items:[]},
    {id:'AL-1',title:'Incoming transfer',severity:'high',network:'ethereum',tx_hash:TX,created_at:'2026-12-01T10:20:00Z',
      details:{timestamp:'2026-12-01T10:15:00Z',source:'provider'}},
  ]);
  await context.caseAssistant.load('AML-1');
  assert.ok(calls.some(([path])=>path==='/api/v1/monitoring/alerts/AL-1'));
  assert.equal(calls.filter(([path])=>path.includes('/monitoring/alerts/')).length,1);
  assert.match(element('caseTimelineContent').innerHTML,/Alert raised · high · Incoming transfer/);
  assert.match(element('caseTimelineContent').innerHTML,/Provider-reported transfer timestamp linked by alert/);
});

test('timeline remains partial and marked when linked-record APIs fail', async () => {
  const { context, element } = workspace([
    {can_edit:true,network:'ethereum',subject_address:ETH,events:[{event_type:'case_created',created_at:'2026-12-01T10:00:00Z',details:{}}]},
    new Error('links unavailable'),
    new Error('runs unavailable'),
  ]);
  await context.caseAssistant.load('AML-1');
  assert.match(element('caseTimelineContent').innerHTML,/Case links are temporarily unavailable/);
  assert.match(element('caseTimelineContent').innerHTML,/Assistant run history is temporarily unavailable/);
  assert.match(element('caseTimelineContent').innerHTML,/Case created/);
  assert.match(element('caOut').innerHTML,/Assistant run history is unavailable/);
});
