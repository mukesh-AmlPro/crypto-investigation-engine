'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/casesnapshot.js'), 'utf8');
function loadHelper(name, nextMarker) {
  const start = source.indexOf('function ' + name);
  const end = source.indexOf(nextMarker, start);
  assert.notEqual(start, -1, name + ' exists');
  assert.notEqual(end, -1, nextMarker + ' exists');
  return new Function(source.slice(start, end) + '\nreturn {buildCaseGraphSnapshot, postCaseGraphSnapshot, setCaseSnapshotUiState};')();
}
const helpers = loadHelper('buildCaseGraphSnapshot', '(function initCaseGraphSnapshot()');

test('snapshot payload uses schema v1 and preserves observed records separately from analyst notes', () => {
  const canvas = {
    kind: 'canvas', version: 2, network: 'ethereum', seed: 'ethereum|0xabc',
    nodes: [{id:'n1', address:'0xabc'}],
    transfers: [{tx_hash:'0x' + 'a'.repeat(64), from_address:'0xabc', to_address:'0xdef', source:'provider', retrieved_at:'2026-12-13T00:00:00Z'}],
    links: [{from:'n1', to:'n2', confidence:'unverified'}],
    memos: [{text:'Analyst note'}], collapsed:['n2'], statement:'Observed data caveat'
  };
  const result = helpers.buildCaseGraphSnapshot(canvas);
  assert.equal(result.schema_version, 1);
  assert.deepEqual(result.graph.nodes, canvas.nodes);
  assert.deepEqual(result.graph.edges[0], {...canvas.transfers[0], evidence_type:'observed_transfer'});
  assert.equal(result.graph.edges[0].tx_hash, canvas.transfers[0].tx_hash);
  assert.deepEqual(result.graph.analyst_links, canvas.links);
  assert.deepEqual(result.graph.analyst_memos, canvas.memos);
  assert.equal(result.graph.statement, canvas.statement);
});

test('snapshot builder rejects missing/incompatible canvas structures', () => {
  assert.throws(() => helpers.buildCaseGraphSnapshot(null), /current canvas is not available/);
  assert.throws(() => helpers.buildCaseGraphSnapshot({kind:'canvas',nodes:[],transfers:null}), /current canvas is not available/);
});

test('snapshot API uses encoded case ID and expected endpoint schema', async () => {
  let called;
  const canvas = {kind:'canvas', nodes:[{id:'node'}], transfers:[]};
  const result = await helpers.postCaseGraphSnapshot(async (url, options) => {
    called = {url, options}; return {snapshot_id:'file-id'};
  }, 'case/a b', canvas);
  assert.equal(called.url, '/api/v1/cases/case%2Fa%20b/evidence/snapshots');
  assert.equal(called.options.method, 'POST');
  const body = JSON.parse(called.options.body);
  assert.equal(body.schema_version, 1);
  assert.deepEqual(body.graph.nodes, canvas.nodes);
  assert.deepEqual(body.graph.edges, []);
  assert.equal(result.snapshot_id, 'file-id');
});

test('snapshot API rejects absent, whitespace, and overlong case IDs before network access', async () => {
  let calls = 0;
  const api = async () => { calls++; };
  for (const id of ['', '  ', 'x'.repeat(201), null]) {
    await assert.rejects(helpers.postCaseGraphSnapshot(api, id, {kind:'canvas',nodes:[],transfers:[]}), /valid existing case ID/);
  }
  assert.equal(calls, 0);
});

test('snapshot progress and result messages use the accessible live status as text', () => {
  const button = {disabled:false, textContent:''};
  const status = {className:'message hidden', textContent:'', role:'status', ariaLive:'polite'};
  helpers.setCaseSnapshotUiState(button, status, 'loading', 'Saving snapshot…');
  assert.equal(button.disabled, true);
  assert.equal(button.textContent, 'Freezing snapshot…');
  assert.equal(status.className, 'message');
  assert.equal(status.textContent, 'Saving snapshot…');

  helpers.setCaseSnapshotUiState(button, status, 'success', '<b>Saved</b>');
  assert.equal(button.disabled, false);
  assert.equal(status.className, 'message success');
  assert.equal(status.textContent, '<b>Saved</b>'); // displayed as text, never parsed as markup

  helpers.setCaseSnapshotUiState(button, status, 'error', 'Case access denied');
  assert.equal(status.className, 'message error');
  assert.equal(status.textContent, 'Case access denied');
  assert.match(source, /setAttribute\('role', 'status'\)/);
  assert.match(source, /setAttribute\('aria-live', 'polite'\)/);
  assert.throws(() => helpers.setCaseSnapshotUiState(button, status, 'unknown', 'x'), /Unknown snapshot UI state/);
});
