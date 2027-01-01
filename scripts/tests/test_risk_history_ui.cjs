'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/risk-history.js'), 'utf8');
require('../../frontend/risk-history.js');
const ui = globalThis.riskHistoryUi;

test('history URL encodes the selected network and wallet address', () => {
  assert.equal(ui.historyUrl('eth/chain', '0xabc ?'), '/api/v1/risk-rules/history/eth%2Fchain/0xabc%20%3F?limit=20');
  assert.equal(ui.historyUrl('ethereum', '0x' + 'a'.repeat(64), 'transaction'),
    '/api/v1/risk-rules/history/ethereum/0x' + 'a'.repeat(64) + '?limit=20&scope=transaction');
});

test('view model preserves saved score, methodology, factors and explicit change fields', () => {
  const model = ui.historyViewModel({risk_history:{status:'recorded'}}, {
    items:[{
      id:'a1', created_at:'2026-12-13T01:00:00Z', score:42.5, band:'Medium',
      methodology_version:'risk-v3', factors:[{factor:'exposure',score:12,contribution:5,weight:20,
        available:true,explanation:'Observed exposure',evidence:'tx:abc'}],
      overrides:['Analyst floor'], floors:[{band:'Medium'}],
      changes_from_previous:{changed:true,score_changes:{score:{from:20,to:42.5}},
        factor_changes:[{factor:'exposure',changes:{score:{from:5,to:12}}}],overrides_changed:true,floors_changed:false}
    }],
    has_more:true, note:'Saved wallet profile history only.'
  });
  assert.equal(model.status,'loaded');
  assert.equal(model.currentStatus,'The current wallet profile assessment was recorded in history.');
  assert.equal(model.hasMore,true);
  assert.equal(model.note,'Saved wallet profile history only.');
  assert.equal(model.entries[0].score,'42.5');
  assert.equal(model.entries[0].methodology,'risk-v3');
  assert.equal(model.entries[0].change,'score changed from 20 to 42.5 Recorded factor changes: exposure (score changed from 5 to 12) Recorded overrides changed.');
  assert.equal(model.entries[0].factors[0].evidence,'tx:abc');
  assert.deepEqual(model.entries[0].overrides,['Analyst floor']);
  assert.deepEqual(model.entries[0].floors,[{band:'Medium'}]);
});

test('unpersisted current assessment is explicit and does not claim it exists in history', () => {
  const model = ui.historyViewModel({risk_history:{status:'unavailable',warning:'Current record was not saved.'}},
    {items:[],has_more:false,note:'Saved wallet profile assessments only.'});
  assert.equal(model.currentStatus,'Current record was not saved.');
  assert.equal(model.entries.length,0);
});

test('missing and malformed API payloads produce unavailable states, not empty history', () => {
  for (const response of [null, {}, {items:null}]) {
    const model = ui.historyViewModel({}, response);
    assert.equal(model.status,'unavailable');
    assert.match(model.message,/API did not return a history list/);
    assert.deepEqual(model.entries,[]);
  }
});

test('malformed individual history entries remain unavailable instead of breaking the timeline', () => {
  const model = ui.historyViewModel({}, {items:[null],has_more:false,note:'History records only.'});
  assert.equal(model.status,'loaded');
  assert.equal(model.entries.length,1);
  assert.equal(model.entries[0].score,'Unavailable (not returned)');
  assert.equal(model.entries[0].band,'Unavailable (not returned)');
  assert.match(model.entries[0].change,/No previous saved assessment/);
});

test('empty history has explicit scope and no prior-assessment inference', () => {
  const model = ui.historyViewModel({risk_history:{status:'unknown'}},
    {items:[],has_more:false,note:'Saved wallet profile history only.'});
  assert.equal(model.status,'loaded');
  assert.equal(model.entries.length,0);
  assert.equal(model.label,'wallet profile');
  assert.equal(model.scope,'wallet');
  assert.match(model.currentStatus,/did not report whether this wallet profile assessment was saved/);
});

test('history rendering uses text nodes and separates unavailable data from returned facts', () => {
  class Element {
    constructor(tag) { this.tag=tag; this.children=[]; this.dataset={}; this.textContent=''; this.attributes={}; }
    appendChild(child) { this.children.push(child); return child; }
    replaceChildren(...children) { this.children=children; }
    setAttribute(name,value) { this.attributes[name]=value; }
  }
  global.document={createElement:tag=>new Element(tag)};
  const container=new Element('div');
  const model=ui.historyViewModel({risk_history:{status:'recorded'}},{items:[{
    id:'<script>x</script>',created_at:'<img>',score:10,band:'Low',methodology_version:'m1',
    factors:[{factor:'<b>',explanation:'<svg onload=alert(1)>',available:true}],
    changes_from_previous:null
  }],has_more:false,note:'<iframe>'});
  ui.renderModel(container,model);
  function collect(node){return [node.textContent,...node.children.flatMap(collect)].join(' ');}
  const rendered=collect(container);
  assert.ok(rendered.includes('<script>x</script>'));
  assert.ok(rendered.includes('<img>'));
  assert.ok(rendered.includes('<svg onload=alert(1)>'));
  assert.ok(rendered.includes('<iframe>'));
  assert.doesNotMatch(source,/\.innerHTML\s*=/);
  assert.match(source,/\.textContent\s*=/);
  delete global.document;
});

test('malformed change flags cannot imply an assessment changed', () => {
  for (const changed of [undefined, null, 'false', 1]) {
    const model = ui.historyViewModel({}, {items:[{changes_from_previous:{changed}}]});
    assert.equal(model.entries[0].change, 'Change comparison is unavailable.');
  }
});

test('transaction history distinguishes changed screening evidence and scope', () => {
  const model = ui.historyViewModel({risk_history:{status:'recorded'}}, {scope:'transaction',items:[{
    id:'tx-1', created_at:'2026-12-16T00:00:00Z', score:95, band:'Critical',
    methodology_version:'risk-v4', flagged_parties:[{address:'0xabc',classification:'Confirmed sanctions address match'}],
    changes_from_previous:{changed:true,score_changes:{score:{from:0,to:95}},factor_changes:[],
      details_changes:[{field:'flagged_parties',from:[],to:[{address:'0xabc',classification:'Confirmed sanctions address match'}]}]}
  }],has_more:false,note:'Saved transaction history only.'}, 'transaction');
  assert.equal(model.scope,'transaction');
  assert.equal(model.label,'transaction');
  assert.equal(model.currentStatus,'The current transaction assessment was recorded in history.');
  assert.match(model.entries[0].change,/flagged_parties changed from/);
  const intel = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  assert.match(intel,/riskHistoryUi\.attachTransaction\(t\)/);
});

test('S7.19.03: validity of the newest saved assessment and of each entry is shown', () => {
  const model = ui.historyViewModel({risk_history: {status: 'recorded'}}, {
    items: [{id: 'a', created_at: '2027-01-01T09:18:02Z', score: 90, band: 'Critical', valid_until: '2027-01-31T09:18:02Z', expired: false},
      {id: 'b', created_at: '2026-11-01T00:00:00Z', score: 20, band: 'Low', valid_until: '2026-12-01T00:00:00Z', expired: true}],
    current_assessment_valid: true, validity_days: 30});
  assert.equal(model.validity, 'The newest saved assessment is still valid. Saved assessments are valid for 30 days.');
  assert.equal(ui.entryValidity(model.entries[0]), 'Valid until 2027-01-31T09:18:02Z');
  assert.equal(ui.entryValidity(model.entries[1]), 'Expired on 2026-12-01T00:00:00Z');
  assert.match(ui.validityText(false, 30), /^The newest saved assessment has expired\./);
  assert.equal(ui.validityText(undefined, 30), null);
  assert.equal(ui.entryValidity({validUntil: null}), null);
});

test('S7.19.02: the as-of answer separates listed, not listed and unknown, and keeps the note', () => {
  assert.equal(ui.asOfUrl('0xab c', '2026-12-31'), '/api/v1/intel/sanctions/as-of?address=0xab%20c&date=2026-12-31');
  const note = 'Based on when AMLPro\'s list syncs saw the entry.';
  assert.equal(ui.asOfText({status: 'listed', date: '2026-12-31', note, matches: [
    {source: 'OFAC SDN List', entity_name: 'LAZARUS GROUP', seen_by_amlpro_from: '2026-12-11T01:52:34Z', listed_on_date: true},
    {source: 'Old list', listed_on_date: false}]}),
  'Listed on 2026-12-31: OFAC SDN List (LAZARUS GROUP), seen by AMLPro from 2026-12-11T01:52:34Z. ' + note);
  assert.match(ui.asOfText({status: 'unknown', date: '2022-01-01', amlpro_first_sync: '2026-12-11T01:52:34Z', matches: []}),
    /^Unknown: 2022-01-01 is before AMLPro first read the lists \(2026-12-11T01:52:34Z\)\.$/);
  assert.match(ui.asOfText({status: 'not listed in ingested lists', date: '2026-12-31', matches: []}), /does not show that it was never listed/);
  assert.equal(ui.asOfText(null), 'The answer could not be read.');
});

test('the as-of form is only offered on the wallet page and is replaced with the wallet', () => {
  assert.match(source, /if \(!profile\.tx_hash\) host\.appendChild\(asOfForm\(profile\.address\)\)/);
  assert.match(source, /host\.querySelectorAll\('\[data-sanctions-as-of\]'\)\.forEach\(el => el\.remove\(\)\)/);
});
