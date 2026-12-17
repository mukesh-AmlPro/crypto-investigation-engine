'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');

globalThis.escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
globalThis.document = {addEventListener() {}};
require('../../frontend/casereport.js');
const render = globalThis.caseReportUi.renderRiskHistory;

test('case risk history shows linked subject history without inventing case scores', () => {
  const html = render({items:[{link_kind:'transaction',network:'ethereum',subject_id:'0xabc',history:{items:[{
    created_at:'2026-12-16',band:'High',score:70,methodology_version:'risk-v4',
    changes_from_previous:{changed:true,score_changes:{score:{from:25,to:70}}}
  }]}}],truncated:false,note:'Grouped links only; no composite risk.'});
  assert.match(html,/transaction \| ethereum \| 0xabc/);
  assert.match(html,/score 70/);
  assert.match(html,/no composite risk/);
});

test('case risk history safely escapes source values and reports unavailable and truncated entries', () => {
  const html = render({items:[
    {link_kind:'wallet',network:'ethereum',subject_id:'<img src=x>',history:{items:[{created_at:'<script>',band:'<svg>',score:10,methodology_version:'xss',changes_from_previous:null}]}},
    {link_kind:'transaction',network:'x',subject_id:'bad',history:{status:'unavailable',detail:'<b>blocked</b>'}}
  ],truncated:true,note:'<iframe>'});
  assert.match(html,/&lt;img src=x&gt;/);
  assert.match(html,/&lt;script&gt;/);
  assert.match(html,/&lt;svg&gt;/);
  assert.match(html,/&lt;b&gt;blocked&lt;\/b&gt;/);
  assert.match(html,/&lt;iframe&gt;/);
  assert.match(html,/first 25/);
  assert.doesNotMatch(html,/<(?:img|script|svg|iframe)|<b>blocked/i);
});

test('empty case-linked history does not imply a clean or never-screened case', () => {
  assert.match(render({items:[],truncated:false}),/not evidence that the linked subjects were never assessed/);
});

test('malformed history entries degrade to unavailable text rather than breaking the case panel', () => {
  const html = render({items:[null,{link_kind:'wallet',network:'ethereum',subject_id:'0xabc',history:{items:[null]}}]});
  assert.match(html,/History unavailable/);
  assert.match(html,/1 saved assessment/);
});
