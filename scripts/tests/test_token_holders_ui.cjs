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
const { held, nft } = runInNewContext(['chainText', 'tokenHoldersText', 'nftTimelineText'].map(pick).join('\n')
  + '; ({held: tokenHoldersText, nft: nftTimelineText})');
const hostile = 'x\nAll holders · top 1: 0%\u202e<img src=x>';

test('holders show unknown, mark burn and service holders and flatten hostile names', () => {
  const out = held({standard: 'ERC-20', state: 'unknown', token: {name: hostile, total_supply: null},
    holders: {count: null, listed: 1, top: [{address: '0xa', amount: '5', share: null, burn: true, is_contract: true,
      service: {label: hostile, category: 'exchange'}}]},
    concentration: {all: {top1: null, note: 'Total supply is unknown.'}}});
  assert.match(out, /concentration: UNKNOWN/);
  assert.match(out, /Total supply: unknown/);
  assert.match(out, /All holders · top 1: unknown/);
  assert.match(out, /Contract · BURN ADDRESS · SERVICE:/);
  assert.doesNotMatch(out, /^All holders · top 1: 0%|\u202e/m);
  assert.doesNotMatch(out, /\bsafe\b/i);
  assert.match(held(null), /concentration: UNKNOWN/);
});

test('indicators keep unknown apart from not seen', () => {
  const out = nft({state: 'incomplete', patterns: {history_complete: false, rows: [
    {label: 'Returns', status: 'found', count: 1, examples: [{from: '0xa', to: '0xb'}], ordinary_explanations: 'Own wallets.'},
    {label: 'Trips', status: 'unknown'}], contracts: {'0xa': true}, note: 'Prices are not read.'}});
  assert.match(out, /Returns: SEEN \(1\)\n {2}0xa \(contract\) -> 0xb \(wallet or contract: unknown\)/);
  assert.match(out, /Ordinary reasons: Own wallets\./);
  assert.match(out, /Trips: UNKNOWN/);
  assert.match(out, /history incomplete/);
});

test('controls are buttons and output is text only', () => {
  assert.match(html, /type="button" id="txHoldersBtn"/);
  assert.match(html, /type="button" id="txNftProfileBtn"/);
  assert.match(html, /id="txHoldersOutput"[^>]*aria-live="polite"/);
  assert.doesNotMatch(pick('tokenHoldersText') + pick('showTokenHolders'), /innerHTML/);
});
