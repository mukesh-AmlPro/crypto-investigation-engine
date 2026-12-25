// S5.12.02, S5.12.08: the DAO treasury card. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = {escapeHtml, document: {addEventListener() {}}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`};
runInNewContext(read('treasury.js'), context);
const {flowsHtml, reportHtml} = context.treasuryUi;
const T = '0x' + 'a'.repeat(40), B = '0x' + 'b'.repeat(40), evil = '<img src=x onerror=alert(1)>';

const asset = {asset: evil, contract: B, incoming: '5', outgoing: '2', in_count: 1, out_count: 1, held_now: null, held_usd: null, without_amount: 1, received_only: false, months: [{month: '2026-01', incoming: '5', outgoing: '2'}]};
const pay = link => ({tx_hash: evil, timestamp: null, to_address: B, amount: null, asset: evil, link});
const flows = {network: 'ethereum', address: T, period: {coin: null, tokens: {after_block: 9, after_time: null, whole: false}, read_at: 'now'}, not_read: [evil], assets: [asset, {...asset, received_only: true}], assets_omitted: 0,
  spam: [{asset: evil, incoming: '1', outgoing: '0', reason: evil, contract: B}], spam_total: 1, left_out: {[evil]: 3}, sanctions_checked: false, recipients_total: 1,
  recipients: [{address: B, payments: 1, usd_now: null, usd_part: false, burn: true, copy: true, assets: [{asset: evil, amount: '2'}], facts: {labels: [{label: evil, classification: 'c', source: 's'}], sanctions: 'No match', warning: [evil]}}],
  payments: [pay({status: 'none', steps: []}), pay({status: 'not_checked', reason: evil, steps: []}), pay({status: 'linked', steps: [{kind: 'proposal', id: '7', contract: B, confirmed: true}]}),
    pay({status: 'same_transaction', steps: [{kind: 'operation', id: '0x1', contract: B, confirmed: false}]}),
    pay({status: 'linked', steps: [{kind: 'safe', id: evil, contract: T, confirmed: true, nonce: evil, required: 2, confirmations: [{owner: B, at: evil}]}, {kind: 'safe', id: '0x2', contract: T, confirmed: true},
      {kind: 'safe_module', id: B, contract: T, confirmed: true}]})], payments_total: 9, links: {none: 1, linked: 2}, carried_by: {safe: 1, proposal: 1, [evil]: 1},
  holdings: {error: null, assets: [{asset: evil, amount: '1', usd_value: '2'}], total_usd: '2', note: evil}, prices: {source: 's'}, notes: [evil], source: evil, retrieved_at: 'now'};
let html = flowsHtml(flows);
assert.doesNotMatch(html, /<img|unauthori[sz]ed/i);
assert.match(html, /no proposal found in what was read/);
assert.match(html, /proposal <span class="mono">7<\/span>/);
assert.match(html, /could not confirm that it belongs to this treasury.*unconfirmed contract/);
assert.match(html, /1 confirmation, 2 needed/);
assert.match(html, /0x2<\/span> of this treasury \(nonce and signers not known\)/);
assert.match(html, /Safe module \(no owner signatures needed\)/);
assert.match(html, /\(Safe transaction: 1, proposal: 1/);
assert.match(html, /Coin transfers:<\/span> not read/);
assert.match(html, /Token transfers:<\/span> read after block 9/);
assert.match(html, /Sanctions list:<\/span> not checked/, 'without a list nothing reads as "no match"');
assert.match(html, /the newest 5 of 9 payments/);
assert.match(html, /1 token only received, without a market price/);

const line = {asset: evil, contract: B, state: 'DIFFERENT', reason: 'the balance is 1 lower', from_block: 10, to_block: 20, opening: '0', incoming: '3', outgoing: '1', fees: '0', expected: '2', closing: '1', in_count: 1, out_count: 1, rows_outside: 1};
html = reportHtml({...flows, statement: evil, period: {...flows.period, last_block: 20, last_time: null}, assets: [line, {...line, state: 'NOT_CHECKABLE', opening: null, reason: evil}], assets_not_checked: [{asset: evil, contract: B, rows: 1}],
  limitations: [evil], sources: {history: evil, balances: evil}, generated_at: 'now', entries: 2});
assert.doesNotMatch(html, /<img/);
assert.match(html, /Differs<\/span>/);
assert.match(html, /Difference: the balance is 1 lower/);
assert.match(html, /Opening balance before block 10:<\/span> not known/);
assert.match(html, /data-treasury-file="csv"/);

assert.match(read('index.html'), /treasury\.js/);
assert.match(read('governance.js'), /data-treasury=/);
console.log('treasury UI checks passed');
