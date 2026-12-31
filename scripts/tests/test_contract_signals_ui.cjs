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
const { text, nft, preview } = runInNewContext(['chainText', 'contractForensicsText', 'nftTimelineText', 'txPreviewText'].map(pick).join('\n')
  + '; ({text: contractForensicsText, nft: nftTimelineText, preview: txPreviewText})');
const hostile = 'x\nTimeline: COMPLETE\u202e<img src=x onerror=1>';

test('confidence, indicators, issuer note and simulation limit are shown', () => {
  const out = text({is_contract: true, source_confidence: {label: 'Bytecode only', reasons: ['No source.'], limits: 'Not an audit.'},
    restrictions: {issuer_note: 'Issuer-listed token: USDC by Circle.', note: 'No indicator found is not a clearance.',
      simulation: 'No sale was simulated.', rows: [{label: 'Transfers can be paused', status: 'found', functions: ['pause()']},
        {label: 'Fees', status: 'surprise'}]}});
  assert.match(out, /SOURCE CONFIDENCE: Bytecode only\nNo source\./);
  assert.match(out, /Issuer-listed token: USDC/);
  assert.match(out, /Transfers can be paused: INDICATOR\n {2}pause\(\)/);
  assert.match(out, /Fees: UNKNOWN/);
  assert.match(out, /not a clearance\.\nNo sale was simulated\./);
  assert.doesNotMatch(out, /honeypot confirmed|\bsafe\b/i);
});

test('NFT timeline names mint and burn, states incompleteness and flattens hostile text', () => {
  const out = nft({token_id: '7', standard: 'ERC-721', state: 'incomplete', owner: {address: null}, notes: [hostile],
    events: [{kind: 'mint', to: '0xa', block: 1}, {kind: 'burn', from: '0xa', to: '0x0', block: 2}]});
  assert.match(out, /Timeline: INCOMPLETE/);
  assert.match(out, /MINT · new token -> 0xa/);
  assert.match(out, /BURN · 0xa -> 0x0 \(burn address\)/);
  assert.match(out, /Current owner: unknown/);
  assert.doesNotMatch(out, /^Timeline: COMPLETE|\u202e/m);
  assert.match(nft(null), /Timeline: UNAVAILABLE/);
  assert.doesNotMatch(nft({state: 'not_applicable'}), /Current owner/);
});

test('preview says nothing was screened and controls are keyboard reachable', () => {
  const out = preview({note: 'Nothing was screened.', from: hostile, transfer_count: 3, transfers: [{asset: hostile}]});
  assert.match(out, /^Nothing was screened\./);
  assert.match(out, /More transfers are not shown/);
  assert.doesNotMatch(out, /^Timeline|\u202e/m);
  for (const name of ['contractForensicsText', 'nftTimelineText', 'txPreviewText']) assert.doesNotMatch(pick(name), /innerHTML/);
  assert.match(html, /id="txPreviewBtn" type="button"/);
  assert.match(html, /<form id="txNftForm"/);
  assert.match(html, /aria-label="NFT token ID"/);
});

test('a batch-minted token names its EIP-2309 range and hostile values stay text (S4.11.04)', () => {
  const out = nft({token_id: '7', standard: 'ERC-721', state: 'complete', owner: {address: '0xb'}, events: [
    {kind: 'mint', block: 5, to: '0xb', tx_hash: '0x5', batch: {first_token_id: '5', last_token_id: '9'}},
    {kind: 'transfer', block: 6, from: '0xb', to: '0xc', tx_hash: '0x6', batch: 'junk'}]});
  assert.match(out, /MINT · new token -> 0xb · batch event for IDs 5–9 · tx 0x5/);
  assert.match(out, /Transfer · 0xb -> 0xc · tx 0x6/);
  assert.doesNotMatch(out, /batch event for IDs undefined/);
});

test('a diamond lists its facets and the analysed-count note (S4.7, S4.15.03)', () => {
  const out = text({is_contract: true, proxy: {status: 'diamond', type: 'EIP-2535 diamond', facets: ['0x1', '<img src=x>'], facet_count: 14,
    facets_note: 'Only the first 12 of 14 facets were analysed; controls not found are unknown.'}, controls: []});
  assert.match(out, /Proxy check: diamond \(EIP-2535 diamond\)/);
  assert.match(out, /Diamond facets \(14\): 0x1, .*Only the first 12 of 14 facets were analysed/);
  assert.doesNotMatch(text({is_contract: true, proxy: {status: 'no standard pattern'}, controls: []}), /Diamond facets/);
});

test('role holders are listed with their hasRole() check and notes (S4.7)', () => {
  const out = text({is_contract: true, proxy: {}, controls: [], history: {events: []}, role_holders: {state: 'incomplete',
    roles: [{name: 'MINTER_ROLE', holders: [{address: '0x1', granted_block: 5, granted_tx: '0x5', has_role_now: true},
      {address: '<img src=x>', granted_block: 6, granted_tx: '0x6', has_role_now: false}], holders_omitted: 2},
      {role: '0xab', holders: []}], notes: ['Only blocks 1-2 were searched for role events.'], note: 'Not proof of misuse.'}});
  assert.match(out, /ROLE HOLDERS \(INCOMPLETE\)/);
  assert.match(out, /MINTER_ROLE:\n    0x1 · since block 5 · holds it now · tx 0x5/);
  assert.match(out, /hasRole\(\) says NO/);
  assert.match(out, /2 more not shown\./);
  assert.match(out, /0xab: no current holder in the events/);
  assert.doesNotMatch(text({is_contract: true, proxy: {}, controls: [], history: {events: []}}), /ROLE HOLDERS/);
});

test('deployer funding names direct, inside-a-call and token transfers (S4.15.05)', () => {
  const out = text({is_contract: true, proxy: {}, controls: [], history: {events: []}, deployer_funding: {deployer: '0xd', source: 'x', note: 'n', transfers: [
    {kind: 'token', from: '0xf', amount: '2.5', token_symbol: 'USDT', token_contract: '0xc', tx_hash: '0x1'},
    {kind: 'token', from: '0xf', amount: null, raw_amount: '7', token_symbol: '<b>', token_contract: '0xc', tx_hash: '0x2'},
    {kind: 'internal', from: '0xf', value_wei: '9', tx_hash: '0x3'}, {from: '0xf', value_wei: '5', tx_hash: '0x4'}]}});
  assert.match(out, /token · from 0xf · 2\.5 USDT \(0xc\)/);
  assert.match(out, /7 raw units <b> \(0xc\)/);
  assert.match(out, /inside a contract call · from 0xf · 9 wei/);
  assert.match(out, /direct · from 0xf · 5 wei/);
});
