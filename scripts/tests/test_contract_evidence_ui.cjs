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
const helper = source.match(/function contractInspectionText\(data, proxy\) \{[\s\S]*?\n\}/);
assert.ok(helper, 'contract evidence formatter exists');
const format = runInNewContext(helper[0] + '; contractInspectionText');

test('provider metadata and on-chain proxy evidence remain separately attributed', () => {
  const result = format({
    provider_verified: true, contract_name: 'TEST FIXTURE contract', compiler_version: '0.8.x',
    proxy_type: 'eip1967', implementations: [{address: '0xSYNTHETIC_IMPL'}],
    abi_entries: 3, abi: [{type: 'function', name: 'owner', signature: 'owner()'}],
    verification_source: 'SYNTHETIC TEST FIXTURE', retrieved_at: '2026-01-01T00:00:00Z',
    verification_note: 'SYNTHETIC TEST FIXTURE only.',
    creation_evidence: {
      status:'available', creator_address:'0x' + 'a'.repeat(40),
      creation_transaction_hash:'0x' + 'b'.repeat(64),
      source:'SYNTHETIC TEST FIXTURE', source_url:'https://fixture.example.test/address',
      retrieved_at:'2026-01-01T00:00:02Z'
    }
  }, {
    is_contract:true, is_proxy:true, proxy_type:'EIP-1967 proxy (UUPS or transparent without a stored admin)',
    slots:{eip1967_implementation:'0xSYNTHETIC_IMPL', eip1967_admin:null},
    evidence:['SYNTHETIC TEST FIXTURE: implementation slot is set.'],
    source:'SYNTHETIC RPC', retrieved_at:'2026-01-01T00:00:01Z'
  });
  assert.match(result, /Provider reports verified ABI/);
  assert.match(result, /Provider proxy type: eip1967/);
  assert.match(result, /0xSYNTHETIC_IMPL/);
  assert.match(result, /owner\(\)/);
  assert.match(result, /SYNTHETIC TEST FIXTURE/);
  assert.match(result, /On-chain standard proxy inspection: EIP-1967 proxy/);
  assert.match(result, /eip1967_implementation=0xSYNTHETIC_IMPL/);
  assert.match(result, /Proxy source: SYNTHETIC RPC/);
  assert.match(result, /Raw storage words and contract owner\/admin role calls are not supplied or inferred/);
  assert.match(result, /Provider-reported contract creator: 0x[a]{40}/);
  assert.match(result, /creation transaction: 0x[b]{64}/);
  assert.match(result, /Creator attribution is not beneficial ownership/);
});

test('missing verification and proxy fields remain unavailable, with no inferred roles or creation facts', () => {
  const result = format({}, null);
  assert.match(result, /Provider verification status not supplied/);
  assert.match(result, /Provider proxy type: not supplied/);
  assert.match(result, /implementation metadata: not supplied/);
  assert.match(result, /ABI unavailable/);
  assert.match(result, /On-chain proxy inspection unavailable/);
  assert.match(result, /not supplied or inferred/);
});

test('bounded ABI display and truncation are reported', () => {
  const abi = Array.from({length: 10}, (_, i) => ({type: 'function', name: 'f' + i}));
  const result = format({abi_entries: 30, abi, abi_truncated: true}, null);
  assert.match(result, /30 entries \(truncated\)/);
  assert.match(result, /f7/);
  assert.doesNotMatch(result, /f8/);
});

test('unverified or malformed creation values are not emitted as attribution', () => {
  const result = format({creation_evidence:{creator_address:'not-an-address', creation_transaction_hash:'fake'}}, null);
  assert.match(result, /Provider-reported contract creator: not supplied/);
  assert.match(result, /creation transaction: not supplied/);
  assert.match(result, /Creator attribution is not beneficial ownership/);
});

test('inspector is reachable from Explorer and output uses textContent with unsupported states', () => {
  assert.match(html, /id="txContractBtn"/);
  assert.match(html, /id="txContractOutput"[^>]*aria-live="polite"/);
  assert.match(source, /NET_BY\[TX\.network\]\?\.family !== 'EVM'/);
  assert.match(source, /no contract is inferred/);
  assert.match(source, /api\('\/api\/v1\/intel\/proxy\/' \+ network \+ '\/' \+ address\)/);
  assert.match(source, /output\.textContent = contractInspectionText\(/);
  assert.match(source, /No verification, proxy, owner, creator, or creation-transaction conclusion is available/);
});

test('absence or invalid ABI counts cannot become zero entries', () => {
  for (const abi_entries of [null, false, '', -1, 1.5, []]) {
    assert.match(format({abi_entries}, null), /ABI: unavailable entries/);
  }
  assert.match(format({abi_entries:0}, null), /ABI: 0 entries/);
});

test('late provider responses cannot overwrite the next transaction or unlock its lookup', async () => {
  const listener = source.match(/\$\('txContractBtn'\)\.addEventListener[\s\S]*?\n\}\);/)[0];
  const reset = source.match(/TX = t;\s+\$\('txContractOutput'\)[^;]+;\s+\$\('txContractBtn'\)[^;]+;/)[0];
  for (const fail of [true, false]) {
    let click;
    const output = {}, button = {addEventListener: (_, fn) => { click = fn; }};
    const requests = [];
    const context = {
      TX:{network:'eth', to:'first'}, t:{network:'eth', to:'second'},
      NET_BY:{eth:{family:'EVM'}}, contractInspectionText:format, abiExport: () => null,
      $: id => id === 'txContractBtn' ? button : output,
      api: () => new Promise((resolve, reject) => requests.push({resolve, reject}))
    };
    runInNewContext(listener, context);
    const first = click();
    runInNewContext(reset, context);
    assert.equal(output.textContent, '');
    assert.equal(button.disabled, false);
    const second = click();
    const loading = output.textContent;
    if (fail) {
      requests[0].reject(new Error('stale metadata'));
      requests[1].reject(new Error('stale proxy'));
    } else {
      requests[0].resolve({contract_name:'old contract'});
      requests[1].resolve({is_contract:true, is_proxy:false});
    }
    await first;
    assert.equal(output.textContent, loading);
    assert.equal(button.disabled, true);
    requests[2].resolve({contract_name:'current contract'});
    requests[3].resolve({is_contract:true, is_proxy:false, slots:{eip1967_implementation:null}});
    await second;
    assert.match(output.textContent, /current contract/);
    assert.equal(button.disabled, false);
  }
});
