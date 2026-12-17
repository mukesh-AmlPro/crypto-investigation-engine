'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const start = source.indexOf('function renderTransactionAssistant(assistant)');
const end = source.indexOf('\nasync function investigateTx', start);
assert.ok(start >= 0 && end > start, 'transaction assistant renderer should exist');
let panel = {innerHTML: ''};
const ctx = {Map, $: id => { assert.equal(id, 'txAssistant'); return panel; },
  esc: value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))};
vm.runInNewContext(source.slice(start, end) + '\nthis.renderTransactionAssistant = renderTransactionAssistant;', ctx);

test('transaction summary displays source-linked factual fields and escapes provider text', () => {
  ctx.renderTransactionAssistant({findings:[{title:'Provider <claim>', statement:'Address <unknown>', evidence_ids:['E1']}],
    evidence:[{id:'E1',source:'TEST & FIXTURE',network:'bitcoin',tx_hash:'abc'}], data_gaps:['Coverage <limited>']});
  assert.match(panel.innerHTML, /Provider &lt;claim&gt;/);
  assert.match(panel.innerHTML, /Address &lt;unknown&gt;/);
  assert.match(panel.innerHTML, /TEST &amp; FIXTURE/);
  assert.match(panel.innerHTML, /Coverage &lt;limited&gt;/);
  assert.match(panel.innerHTML, /does not infer ownership/);
});

test('empty transaction explanation has an explicit empty state', () => {
  ctx.renderTransactionAssistant({findings:[], evidence:[], data_gaps:[]});
  assert.match(panel.innerHTML, /No transaction explanation is available/);
});
