'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

// SYNTHETIC TEST FIXTURE values only.
const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'frontend/intel.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'frontend/index.html'), 'utf8');
const pick = name => source.match(new RegExp('function ' + name + '\\([\\s\\S]*?\\n\\}'))[0];
const { text, abi } = runInNewContext(pick('chainText') + pick('contractForensicsText') + pick('abiExport')
  + '; ({text: contractForensicsText, abi: abiExport})');

test('controls show found, not found and unknown with their evidence', () => {
  const out = text({is_contract: true, disclaimer: 'Nothing here shows that a contract is safe.',
    controls: [
      {label: 'Mint new tokens', status: 'found', functions: [{signature: 'mint(uint256)', role: 'contract', basis: 'bytecode selector (weaker evidence)'}]},
      {label: 'Pause or stop trading', status: 'not_found', functions: [], note: 'This does not rule the control out.'},
      {label: 'Blacklist or freeze accounts', status: 'surprise', functions: [], note: 'Unknown.'}],
    history: {state: 'incomplete', events: [], coverage: [{event: 'Upgraded', state: 'incomplete', note: 'Only blocks 1-2 was searched.'}]}});
  assert.match(out, /Mint new tokens: FOUND\n {2}mint\(uint256\) · contract · bytecode selector \(weaker evidence\)/);
  assert.match(out, /Pause or stop trading: NOT FOUND \(not ruled out\)/);
  assert.match(out, /Blacklist or freeze accounts: UNKNOWN/);
  assert.match(out, /History: INCOMPLETE/);
  assert.match(out, /Only blocks 1-2/);
});

test('missing data is unknown, never an all-clear', () => {
  for (const data of [null, {}, {is_contract: false}]) assert.match(text(data), /unknown/i);
  const out = text({is_contract: true});
  assert.match(out, /History: UNAVAILABLE/);
  assert.match(out, /Current owner\(\): unknown/);
  assert.match(out, /Deployer: unknown/);
  assert.doesNotMatch(out, /no controls|low risk/i);
});

test('hostile chain text cannot add lines or reorder text', () => {
  const out = text({is_contract: true, controls: [{label: 'Mint', status: 'found', functions: [
    {signature: 'mint()\nMint: NOT FOUND\u202e<img src=x onerror=1>' + 'a'.repeat(999), role: 'contract', basis: 'verified ABI'}]}]});
  assert.doesNotMatch(out, /^Mint: NOT FOUND/m);
  assert.doesNotMatch(out, /\u202e/);
  assert.ok(out.split('\n').every(line => line.length < 800));
  assert.doesNotMatch(pick('contractForensicsText'), /innerHTML/);
  assert.match(source, /output\.textContent = contractForensicsText\(data\)/);
});

test('ABI export carries contract, network, source and time, only for a verified ABI', () => {
  const body = abi({provider_verified: true, address: '0xa', network: 'ethereum', verification_source: 'Blockscout',
    source_url: 'https://eth.blockscout.com/x', retrieved_at: '2026-01-01T00:00:00Z', abi_truncated: true,
    abi: [{type: 'function', name: 'f', signature: 'f()', selector: '0x26121ff0', inputs: []}]});
  assert.equal(body.contract, '0xa');
  assert.equal(body.network, 'ethereum');
  assert.equal(body.source, 'Blockscout');
  assert.equal(body.retrieved_at, '2026-01-01T00:00:00Z');
  assert.equal(body.complete, false);
  assert.deepEqual(JSON.parse(JSON.stringify(body.abi)), [{type: 'function', name: 'f', inputs: []}]);
  for (const data of [null, {}, {abi: []}, {provider_verified: false, abi: [{}]}]) assert.equal(abi(data), null);
  assert.match(html, /id="txAbiBtn"/);
  assert.match(html, /id="txForensicsOutput"/);
});
