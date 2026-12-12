'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values below are fabricated only for formatter regressions.
const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'frontend/intel.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'frontend/index.html'), 'utf8');
const helper = source.match(/function contractInspectionText\(data\) \{[\s\S]*?\n\}/);
assert.ok(helper, 'contract evidence formatter exists');
const format = runInNewContext(helper[0] + '; contractInspectionText');

test('provider metadata shows verification, proxy implementation, ABI and provenance separately', () => {
  const result = format({
    provider_verified: true, contract_name: 'TEST FIXTURE contract', compiler_version: '0.8.x',
    proxy_type: 'eip1967', implementations: [{address: '0xSYNTHETIC_IMPL'}],
    abi_entries: 3, abi: [{type: 'function', name: 'owner', signature: 'owner()'}],
    verification_source: 'SYNTHETIC TEST FIXTURE', retrieved_at: '2026-01-01T00:00:00Z',
    verification_note: 'SYNTHETIC TEST FIXTURE only.'
  });
  assert.match(result, /Provider reports verified ABI/);
  assert.match(result, /Provider proxy type: eip1967/);
  assert.match(result, /0xSYNTHETIC_IMPL/);
  assert.match(result, /owner\(\)/);
  assert.match(result, /SYNTHETIC TEST FIXTURE/);
  assert.match(result, /EIP-1967 raw slot values, owner\/admin role calls, contract creator, and creation transaction/);
});

test('missing verification and proxy fields remain unavailable, with no inferred roles or creation facts', () => {
  const result = format({});
  assert.match(result, /Provider verification status not supplied/);
  assert.match(result, /Provider proxy type: not supplied/);
  assert.match(result, /implementation metadata: not supplied/);
  assert.match(result, /ABI unavailable/);
  assert.match(result, /These are not inferred/);
});

test('bounded ABI display and truncation are reported', () => {
  const abi = Array.from({length: 10}, (_, i) => ({type: 'function', name: 'f' + i}));
  const result = format({abi_entries: 30, abi, abi_truncated: true});
  assert.match(result, /30 entries \(truncated\)/);
  assert.match(result, /f7/);
  assert.doesNotMatch(result, /f8/);
});

test('inspector is reachable from Explorer and output uses textContent with unsupported states', () => {
  assert.match(html, /id="txContractBtn"/);
  assert.match(html, /id="txContractOutput"[^>]*aria-live="polite"/);
  assert.match(source, /NET_BY\[TX\.network\]\?\.family !== 'EVM'/);
  assert.match(source, /no contract is inferred/);
  assert.match(source, /output\.textContent = contractInspectionText\(data\)/);
  assert.match(source, /No verification, proxy, owner, creator, or creation-transaction conclusion is available/);
});
