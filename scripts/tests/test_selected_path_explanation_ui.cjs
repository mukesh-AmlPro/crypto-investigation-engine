'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const start = source.indexOf('function pathExplanationHtml(explanation)');
const end = source.indexOf('\nfunction renderTraceTables(t)', start);
assert.ok(start >= 0 && end > start, 'path explanation renderer should exist');
const ctx = {Map, esc: value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))};
vm.runInNewContext(source.slice(start, end) + '\nthis.pathExplanationHtml = pathExplanationHtml;', ctx);

test('selected path renders cited provider evidence safely and preserves attribution limits', () => {
  const html = ctx.pathExplanationHtml({status:'ok', findings:[{title:'Observed <step>',statement:'Transfer <observed>',evidence_ids:['E1']}],
    evidence:[{id:'E1',network:'bitcoin',tx_hash:'fixture-hash',from_address:'source',to_address:'target',amount:'1',asset:'BTC',source:'TEST & FIXTURE'}],
    data_gaps:[],withheld:[]});
  assert.match(html, /Observed &lt;step&gt;/);
  assert.match(html, /fixture-hash/);
  assert.match(html, /TEST &amp; FIXTURE/);
  assert.match(html, /does not establish common ownership/);
});

test('bounded no-path result explains uncertainty without claiming absence', () => {
  const html = ctx.pathExplanationHtml({status:'no_path_found', findings:[],evidence:[],withheld:[],
    data_gaps:['No path within bounded trace; not proof.']});
  assert.match(html, /not proof that no connection exists/);
  assert.match(html, /No path within bounded trace/);
});
