'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const capabilities = require('../../frontend/network-capabilities.js');

test('matrix separates declared adapter features from observed source checks', () => {
  const rows = capabilities.rows({
    capabilities: ['validate', 'balance', 'history', 'transaction'],
    health: {checks: {balance: 'ok', history: 'partial: sampled history'}}
  });
  assert.equal(rows.find(row => row.key === 'balance').declared, true);
  assert.equal(rows.find(row => row.key === 'balance').liveStatus, 'Passed at latest live source check');
  assert.equal(rows.find(row => row.key === 'history').liveStatus, 'partial: sampled history');
  assert.equal(rows.find(row => row.key === 'trace').declared, false);
  assert.equal(rows.find(row => row.key === 'trace').liveStatus, 'Not checked');
});

test('missing capability and health metadata is reported as unknown, not unsupported', () => {
  const rows = capabilities.rows({});
  assert.ok(rows.every(row => row.declared === false && row.liveStatus === 'Not checked'));
  assert.match(capabilities.matrixHtml({}), /do not prove a capability is unsupported/);
});

test('capability summaries stay plain text and matrices never inject unknown metadata', () => {
  assert.equal(capabilities.cardSummary({capabilities: ['validate', '<img src=x onerror=1>']}),
    'Address validation · <img src=x onerror=1>');
  const html = capabilities.matrixHtml({capabilities: ['<script>alert(1)</script>']});
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /script/);
});

test('the public table shows products only; the investigator network centre uses the matrix helper', () => {
  const home = fs.readFileSync(path.join(__dirname, '../../frontend/home.js'), 'utf8');
  const intel = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  const publicHtml = fs.readFileSync(path.join(__dirname, '../../frontend/home.html'), 'utf8');
  const appHtml = fs.readFileSync(path.join(__dirname, '../../frontend/index.html'), 'utf8');
  assert.doesNotMatch(home + fs.readFileSync(path.join(__dirname, '../../frontend/coverage.js'), 'utf8'), /live_status|checked_at|checks/);
  assert.match(intel, /AMLProNetworkCapabilities\.matrixHtml/);
  assert.doesNotMatch(publicHtml, /network-capabilities\.js|Adapter contract/);
  assert.match(appHtml, /network-capabilities\.js[\s\S]*intel\.js/);
});

test('synthetic adapter contract evidence stays separate from declarations and live checks', () => {
  const network = {capabilities:['balance','history'],health:{checks:{balance:'ok',history:'failed: timeout'}}};
  const contract = {
    network:'synthetic',adapter_contract_status:'PARTIAL',declared_capabilities:['balance'],
    capability_contracts:[{capability:'balance',status:'PASS',evidence_kind:'adapter_contract'}]
  };
  const rows = capabilities.rows(network,contract,'available');
  assert.deepEqual(rows.find(row=>row.key==='balance'),{
    key:'balance',label:'Native balance',declared:true,contractStatus:'PASS',
    liveStatus:'Passed at latest live source check'
  });
  assert.equal(rows.find(row=>row.key==='history').contractStatus,'Not assessed');
  assert.equal(rows.find(row=>row.key==='history').liveStatus,'failed: timeout');
  assert.equal(rows.find(row=>row.key==='trace').contractStatus,'Not assessed');
  const html=capabilities.matrixHtml(network,contract,'available');
  assert.match(html,/Structural contract/);
  assert.match(html,/runtime structural inspection/);
  assert.match(html,/FAIL does not establish that a network is unsupported/);
  assert.match(capabilities.cardContractSummary(contract,'available'),/PARTIAL \(structural only; not a live capability check\)/);
});

test('loading, unavailable, unknown and unverified contract states stay explicit', () => {
  const network = {capabilities:['balance'],health:{checks:{balance:'ok'}}};
  assert.equal(capabilities.rows(network,null,'loading').find(row=>row.key==='balance').contractStatus,'Loading');
  assert.equal(capabilities.rows(network,null,'unavailable').find(row=>row.key==='balance').contractStatus,'Unavailable');
  const unknown={adapter_contract_status:'UNVERIFIED',capability_contracts:[{capability:'balance',status:'UNVERIFIED'}]};
  assert.equal(capabilities.rows(network,unknown,'available').find(row=>row.key==='balance').contractStatus,'UNVERIFIED');
  assert.equal(capabilities.rows(network,{adapter_contract_status:'MYSTERY',capability_contracts:[{capability:'balance',status:'MYSTERY'}]},'available').find(row=>row.key==='balance').contractStatus,'Unknown');
  assert.match(capabilities.cardContractSummary(null,'unavailable'),/Unavailable/);
});

test('only the signed-in network centre asks for adapter contracts', () => {
  const home = fs.readFileSync(path.join(__dirname, '../../frontend/home.js'), 'utf8');
  const intel = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  assert.doesNotMatch(home,/capability-contracts/);  // it needs a sign-in, so visitors only ever saw "Unavailable"
  assert.match(intel,/api\('\/api\/v1\/chains\/capability-contracts'\)/);
  assert.match(intel,/renderNetworkCentre\(d, emptyContractMap, 'loading'\)/);
  assert.match(intel,/renderNetworkCentre\(d, null, 'unavailable'\)/);
});
