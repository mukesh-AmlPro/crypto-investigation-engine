'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');
const { test } = require('node:test');

const root = join(__dirname, '../..');
const intel = readFileSync(join(root, 'frontend/intel.js'), 'utf8');
const flow = readFileSync(join(root, 'frontend/flow.js'), 'utf8');
const helper = intel.match(/function traceGapRecords\(nodes\) \{[\s\S]*?\n\}/);
assert.ok(helper, 'trace gap helper is present');
const traceGapRecords = runInNewContext(`${helper[0]}; traceGapRecords`);

test('partial and unexpanded histories become unresolved markers, not observed transfers', () => {
  const gaps = traceGapRecords([
    { address: 'seed', expanded: true, history_coverage: 'COMPLETE' },
    { address: 'frontier', expanded: false, history_coverage: 'UNKNOWN' },
    { address: 'partial', expanded: true, history_coverage: 'PARTIAL' },
    { address: 'failed', expanded: true, history_coverage: 'ERROR', error: 'timeout' }
  ]);
  assert.deepEqual(Array.from(gaps, g => g.address), ['frontier', 'partial', 'failed']);
  assert.match(gaps[0].reason, /no next transfer is asserted/);
  assert.match(gaps[2].reason, /provider request failed/);
  assert.equal(gaps[0].tx_hash, undefined);
  assert.equal(gaps[0].to, undefined);
});

test('only HTTP(S) provenance URLs are retained for coverage markers', () => {
  const gaps = traceGapRecords([
    { address: 'safe', expanded: false, source_url: 'https://provider.example/history' },
    { address: 'unsafe', expanded: false, source_url: 'javascript:alert(1)' }
  ]);
  assert.equal(gaps[0].source_url, 'https://provider.example/history');
  assert.equal(gaps[1].source_url, null);
});

test('trace edges are keyboard activatable and edge evidence includes block and source', () => {
  assert.match(intel, /data-edge="\$\{idx\}" role="button" tabindex="0"/);
  assert.match(intel, /function selectEdge\(index\)/);
  assert.match(intel, /\['Transaction', txLink\(G\.network, e\.tx_hash\)\], \['Block'/);
  assert.match(intel, /data-gap="\$\{esc\(gap\.address\)\}"/);
  assert.match(intel, /stroke-dasharray="5 4"/);
  assert.match(intel, /no destination address, transaction hash, or fund movement is asserted/);
  assert.match(flow, /e\.txs\.map\(fcEvidenceCard\)/);
});

const ctx = {
  fcAddr: a => a.toLowerCase(), fcKey: t => t.tx_hash, tNet: t => t.net, short: v => v,
  fmtTime: t => t, escapeHtml: s => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;')
};
for (const name of ['fcTransfer', 'fcEvidenceGaps', 'fcBridgeState', 'fcEvidenceTx', 'fcEvidenceCard']) {
  const start = flow.indexOf('function ' + name + '(');
  assert.ok(start >= 0);
  runInNewContext(flow.slice(start, flow.indexOf('\n}', start) + 2), ctx);
}
const row = {from: 'A', to: 'B', tx_hash: 'abc', asset: 'ETH', amount: '1',
  timestamp: '2026-12-19T00:00:00Z', block: 0, source: 'Fixture node', retrieved_at: '2026-12-20T00:00:00Z'};

test('trace and transaction rows retain provenance, including block zero', () => {
  const tx = ctx.fcTransfer('ethereum', row, {block: 10});
  assert.equal(tx.from_address, 'a');
  assert.equal(tx.to_address, 'b');
  assert.equal(tx.block, 0);
  const html = ctx.fcEvidenceCard(tx, 0);
  for (const field of ['Observed', 'data-tx="abc"', 'Fixture node', row.timestamp, row.retrieved_at, '<dt>Block</dt><dd>0</dd>']) {
    assert.ok(html.includes(field), field);
  }
  const child = ctx.fcTransfer('ethereum', {from_address:'A', to_address:'B', block_number: 23}, row);
  assert.equal(child.block, 23);
  assert.equal(child.tx_hash, row.tx_hash);
  assert.equal(child.source, row.source);
  assert.equal(child.retrieved_at, row.retrieved_at);
});

test('imported, failed or incomplete rows cannot be labelled observed', () => {
  for (const patch of [{imported:true}, {source:'Unknown'}, {source:42}, {tx_hash:''}, {status:'reverted'},
    {retrieved_at:null}, {timestamp:'invalid'}, {asset:''}, {amount:null}]) {
    const html = ctx.fcEvidenceCard({...row, ...patch}, 1);
    assert.match(html, /Unverified/);
    assert.match(html, /Evidence gaps/);
    assert.doesNotMatch(html, />Observed</);
  }
  const html = ctx.fcEvidenceCard({...row, source:'<img>', tx_hash:'" onfocus="oops'}, 0);
  assert.doesNotMatch(html, /<img>|" onfocus="/);
  assert.match(html, /&lt;img/);
});

test('a checked bridge is inferred, missing evidence or an import stays unverified', () => {
  const bridge = {source_tx:'A', dest_tx:'B', confidence:'Possible', checked_at:row.timestamp, checks:[{result:'match'}]};
  assert.equal(ctx.fcBridgeState(bridge), 'Inferred');
  for (const patch of [{checks:[]}, {imported:true}, {dest_tx:null}, {confidence:'Insufficient evidence'}]) {
    assert.equal(ctx.fcBridgeState({...bridge, ...patch}), 'Unverified');
  }
});

const layout = runInNewContext(flow.slice(flow.indexOf('function fcCaptionLayout('),
  flow.indexOf('function fcRender()')) + '; fcCaptionLayout', {
  FC_W: 200, FC_H: 58, escapeHtml: ctx.escapeHtml
});

test('Trace captions fit between cards and yield to other visible nodes', () => {
  const place = layout([{x: 0, y: 0}, {x: 350, y: 0}, {x: -200, y: -58}]);
  assert.equal(place(110, 0, 'Long transfer description', '#1'), '');
  assert.match(place(175, 0, 'Long transfer description', '#1'), />#1<\/text>/);
  assert.equal(place(-100, -58, 'Bridge details', 'Bridge'), '');
});

test('Trace bridge and transfer captions share space only across separate renders', () => {
  const place = layout([]);
  assert.match(place(199, 57, 'A<B', '#1'), /A&lt;B/);
  assert.equal(place(201, 59, 'Bridge details', 'Bridge'), '');
  assert.match(layout([])(201, 59, 'Bridge details', 'Bridge'), /Bridge details/);
  assert.match(flow, /data-edge="link:.*<title>.*escapeHtml\(name\)/);
});
