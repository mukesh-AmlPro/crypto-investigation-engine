'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const test = require('node:test');

const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'frontend/intel.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'frontend/index.html'), 'utf8');
const helper = source.match(/function nftIdentityLabel\(transfer\) \{[\s\S]*?\n\}/);
assert.ok(helper, 'NFT identifier formatter exists');
const tokenIdText = runInNewContext(source.match(/function tokenIdText\(value\) \{[\s\S]*?\n\}/)[0] + '; tokenIdText');
const format = runInNewContext(helper[0] + '; nftIdentityLabel', {tokenIdText});

// SYNTHETIC TEST FIXTURE values are fabricated for these formatter regressions only.
test('ERC-721 and ERC-1155 evidence preserves the returned token standard and ID', () => {
  assert.equal(format({kind: 'nft', token_standard: 'ERC-721', token_id: '42'}), 'ERC-721 #42');
  assert.equal(format({kind: 'multi_token', token_standard: 'ERC-1155', token_id: '9001'}), 'ERC-1155 #9001');
});

test('missing identifiers remain explicit and do not infer a token standard', () => {
  assert.equal(format({kind: 'nft'}), 'NFT token ID unavailable');
  assert.equal(format({kind: 'multi_token', token_id: '7'}), 'Multi-token token ID #7');
  assert.equal(format({kind: 'native'}), '—');
  assert.equal(format({kind: 'nft', token_standard: 'UNKNOWN', token_id: '8'}), 'NFT token ID #8');
});

test('wallet and transaction tables display and search the returned NFT identifier fields', () => {
  assert.match(html, /<th>Token standard \/ ID<\/th>/);
  assert.match(source, /colspan="9" class="empty"/);
  assert.match(source, /nftIdentityLabel\(t\)/);
  assert.match(source, /tokenIdText\(t\.token_id\), t\.token_standard/);
  assert.match(source, /'Type', 'Place in transaction', 'Token standard \/ ID'/);
  assert.match(source, /nftIdentityLabel\(x\)/);
});

test('UI does not infer NFT ownership or creator identity', () => {
  assert.match(source, /Token standard \/ ID/);
  assert.doesNotMatch(source, /NFT owner verified|NFT creator identified/);
});

test('token IDs preserve zero and exact large strings but reject lossy numbers', () => {
  const label = token_id => format({kind:'nft', token_standard:'ERC-721', token_id});
  assert.equal(label(0), 'ERC-721 #0');
  assert.equal(label('9007199254740993'), 'ERC-721 #9007199254740993');
  for (const id of [Number.MAX_SAFE_INTEGER + 1, -1, 1.5, false, {}, [], '  ']) {
    assert.equal(label(id), 'NFT token ID unavailable');
  }
});

test('wallet search can isolate exact token ID zero despite every EVM hash containing 0', () => {
  const query = {value: '#0'};
  const rows = [0, '10', '100', null, '9007199254740993', Number.MAX_SAFE_INTEGER + 1].map(token_id =>
    ({token_id, token_standard: 'ERC-1155', tx_hash: '0xabc', from_address: '0xdef'}));
  const code = source.match(/function filteredRows\(\) \{[\s\S]*?\n\}/)[0];
  const search = runInNewContext(code + '; filteredRows', {
    tokenIdText, W: {rows}, $: id => id === 'fText' ? query : {value: '', checked: false}
  });
  assert.deepEqual(search(), [rows[0]]);
  query.value = ' #9007199254740993 ';
  assert.deepEqual(search(), [rows[4]]);
  query.value = '#9007199254740992';
  assert.deepEqual(search(), []);
  query.value = '#';
  assert.deepEqual(search(), []);
  query.value = 'erc-1155';
  assert.deepEqual(search(), rows);
  query.value = '0xDeF';
  assert.deepEqual(search(), rows);
  assert.match(html, /id="fText"[^>]+aria-label="[^"]*#.*"/);
});

test('a filtered ID stays visible above the scrolling table and does not survive a changed query', () => {
  const field = {value: '#0'};
  const nodes = {fText: field, wTxRows: {}, wTxCaption: {}, wPageInfo: {}};
  const wallet = {profile:{network:'ethereum'}, rows:[{token_id:0}], page:0, cursor:'more'};
  const code = source.match(/function renderTxRows\(\) \{[\s\S]*?\n\}/)[0];
  const render = runInNewContext(code + '; renderTxRows', {
    $: id => nodes[id], PAGE_SIZE: 50, W:wallet, filteredRows:()=>wallet.rows, tokenIdText,
    nftIdentityLabel:format, esc:String, amountCell:()=>0, fmtTime:()=>'', addrLink:()=>'', txLink:()=>''
  });
  render();
  assert.match(nodes.wTxCaption.textContent, /Token ID #0 .*More history/);
  field.value = '#other';
  wallet.rows = [];
  render();
  assert.match(nodes.wTxCaption.textContent, /^No token ID matches/);
  field.value = '';
  wallet.cursor = null;
  render();
  assert.equal(nodes.wTxCaption.textContent, 'Showing retrieved history');
  assert.match(html, /id="wTxCaption" role="status"/);
});
