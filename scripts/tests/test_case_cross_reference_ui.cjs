'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/caseintake.js'), 'utf8');

function api() {
  const sandbox = {
    NETS: [
      {id: 'ethereum', family: 'EVM'},
      {id: 'bitcoin', family: 'UTXO'},
      {id: 'tron', family: 'ACCOUNT'}
    ],
    escapeHtml: value => String(value ?? '').replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch])),
    addrLink: (network, address) => '[' + network + ':' + address + ']',
    document: {addEventListener() {}, getElementById() { return null; }},
    location: {hash: '#cases'}
  };
  vm.runInNewContext(source, sandbox);
  return sandbox.caseCrossReferenceUx;
}

test('cross-case panel states server visibility and keeps the ownership limitation explicit', () => {
  const ux = api();
  const panel = ux.panel();
  assert.match(panel, /server filters the case list by tenant and your owner, assignment, or reviewer access/i);
  assert.match(panel, /each case-link request checks access again/i);
  assert.match(panel, /does not establish shared ownership, identity, control, or wrongdoing/i);
  assert.equal(ux.pageSize, 25);
  assert.equal(ux.concurrency, 4);
});

test('groups exact wallet references across distinct visible cases and applies EVM-only case folding', () => {
  const ux = api();
  const records = [
    {case: {id:'case-a', title:'A'}, wallets:[
      {network:'ethereum', address:'0xAbCd', reference_type:'case subject'},
      {network:'ethereum', address:'0xabcd', reference_type:'linked wallet'}
    ]},
    {case: {id:'case-b', title:'B'}, wallets:[
      {network:'ethereum', address:'0xabcd', reference_type:'linked wallet'}
    ]},
    {case: {id:'case-c', title:'C'}, wallets:[
      {network:'bitcoin', address:'AbCd', reference_type:'linked wallet'}
    ]},
    {case: {id:'case-d', title:'D'}, wallets:[
      {network:'bitcoin', address:'abcd', reference_type:'linked wallet'}
    ]}
  ];
  const groups = ux.groups(records);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].cases.size, 2);
  const html = ux.html({records, total: 4, offset: 4, failures: 0});
  assert.match(html, /seen in 1 other visible case/);
  assert.match(html, /case-a/);
  assert.match(html, /case-b/);
  assert.match(html, /case subject, linked wallet/);
  assert.match(html, /Loaded 4 of 4 case\(s\) visible to your account/);
  assert.doesNotMatch(html, /common owner|same person|criminal/i);
});

test('empty and list-error states are explicit', () => {
  const ux = api();
  assert.match(ux.html({records: [], total: 0, offset: 0, failures: 0}), /No cases are visible to your account/);
  assert.match(ux.html({records: [], total: 0, offset: 0, error: 'Access check failed'}), /Access check failed/);
  assert.match(ux.html({records: [{case:{id:'c1',title:'Visible'},wallets:[{network:'ethereum',address:'0x1',reference_type:'case subject'}]}], total:2, offset:1, failures:0, error:'<script>blocked</script>'}), /&lt;script&gt;blocked&lt;\/script&gt;/);
  assert.match(ux.html({records: [], total: 8, offset: 0, failures: 1}), /wallet links could not be read for 1 visible case/i);
  assert.match(ux.html({records: [], total: 8, offset: 0, failures: 0}), /only loaded pages/);
});

test('case list paging and wallet-link requests stay bounded and use server-authorized endpoints', async () => {
  const ux = api();
  const cases = Array.from({length: 9}, (_, i) => ({id:'case-' + i, title:'Case ' + i, network:'ethereum'}));
  const calls = [];
  let active = 0, maximum = 0;
  const request = async path => {
    calls.push(path);
    if (path.startsWith('/api/v1/cases?')) return {items: cases, total: 34};
    active++;
    maximum = Math.max(maximum, active);
    await new Promise(resolve => setTimeout(resolve, 2));
    active--;
    return {items:[{kind:'wallet', network:'ethereum', reference:'0xA' + path.match(/case-(\d+)/)[1]}]};
  };
  const page = await ux.load(request, 0);
  assert.equal(page.records.length, 9);
  assert.equal(page.total, 34);
  assert.equal(page.caseCount, 9);
  assert.equal(page.nextOffset, 9);
  assert.equal(page.failures, 0);
  assert.ok(maximum <= 4);
  assert.equal(calls[0], '/api/v1/cases?limit=25&offset=0');
  assert.equal(calls.filter(path => /\/api\/v1\/cases\/case-\d+\/links$/.test(path)).length, 9);
  assert.ok(calls.every(path => path === '/api/v1/cases?limit=25&offset=0' || /^\/api\/v1\/cases\/case-\d+\/links$/.test(path)));
});

test('a failed per-case link read is counted as incomplete without exposing inaccessible case details', async () => {
  const ux = api();
  const result = await ux.load(async path => {
    if (path.startsWith('/api/v1/cases?')) return {items:[{id:'private-case', title:'Private', network:'ethereum', subject_address:'0xaaa'}], total:1};
    throw new Error('not found');
  }, 0);
  assert.equal(result.failures, 1);
  assert.equal(result.records[0].wallets.length, 1);
  const html = ux.html({records:result.records, total:result.total, offset:result.nextOffset, failures:result.failures});
  assert.match(html, /wallet links could not be read for 1 visible case/i);
  assert.match(html, /results may be incomplete/i);
});
