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
  assert.match(flow, /\['Time', 'Block', 'Amount', 'Transaction', 'Source', 'Retrieved', ''\]/);
});
