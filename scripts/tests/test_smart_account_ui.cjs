// S4.13: smart account cards escape chain text and keep roles apart.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert');
const vm = require('node:vm');

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const sandbox = {escapeHtml: esc, addrLink: (n, a) => esc(a), txLink: (n, h) => esc(h), encodeURIComponent};
sandbox.globalThis = sandbox;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/smartaccount.js'), 'utf8'), sandbox);
const ui = sandbox.smartAccountUi;
const bad = '<img src=x onerror=1>';

const card = ui.delegationHtml({network: 'ethereum', state: 'delegated', delegate: bad, note: bad, warning: [bad],
  labels: [{label: bad, classification: bad, source: bad, source_url: ''}]});
assert(!card.includes(bad) && card.includes('high-risk delegate'));
assert(ui.delegationHtml({state: 'unknown', note: 'x'}).includes('Unknown'));
assert(!ui.historyHtml('ethereum', {available: false, items: [], note: bad}).includes(bad));
const tx = ui.txHtml({network: 'ethereum', paid_by: bad, authorizations: {items: [{effect: bad, problem: bad, basis: bad, chain_id: bad, nonce: bad}]},
  user_operations: [{account: bad, bundler: bad, paymaster: null, beneficiary: null, entry_point: bad, verified: false}]});
assert(!tx.includes(bad));
assert(tx.includes('can be different people') && tx.includes('not the account that acted') && tx.includes('unverified'));
assert.strictEqual(ui.txHtml({network: 'ethereum', authorizations: null, user_operations: []}), '');
assert(!/\bsafe\b/i.test(card + tx));
sandbox.fmtTime = t => t;
const lock = ui.txHtml({network: 'ethereum', user_operations: [], timelock: {note: 'N', omitted: 2, unreadable: 1, items: [
  {contract: bad, operation: bad, step: 'planned', style: bad, confirmed: false, target: bad, function: bad, arguments: bad, value_wei: '5', delay_seconds: 172800, minimum_delay_seconds: null, state_now: 'unknown'}]}});
assert(!lock.includes(bad) && lock.includes('2 days') && lock.includes('unconfirmed') && lock.includes('2 more steps') && lock.includes('1 timelock events could not be read'));
// S2.14: who paid, what was called and what moved; signed by one and sent by another.
const op = {account: bad, bundler: bad, paymaster: bad, beneficiary: bad, entry_point: bad, entry_point_version: bad, verified: true, success: true, gas_payer: 'paymaster', gas_paid: bad, paid_to_paymaster: [{symbol: bad, amount: null, raw: '7', token: bad}],
  calls: [{to: bad, value: bad, selector: bad, function: null, runs_foreign_code: true}], calls_total: 3, calls_note: bad, moves: [{way: 'sent', other: bad, symbol: null, amount: null, raw: bad, token: bad}], moves_total: 1};
const signed = {signer: bad, sent_by: bad, contract: bad, to: bad, token: bad, symbol: bad, amount: bad, sponsored: true, success: false, proven: false, call: null};
const paid = ui.txHtml({network: 'ethereum', user_operations: [op], sponsored: {symbol: bad, notes: [bad], labels: {[bad]: [bad]}, signed: [{...signed, kind: 'signed transfer'}, {...signed, kind: 'relayed call', proven: true, call: op.calls[0]}], signed_total: 5,
  fee: {paid_by: bad, amount: bad, symbol: bad, at_least: true, paid_back: bad}}});
assert(!paid.includes(bad));
for (const word of ['sponsored', 'runs that contract', '2 more are not shown', '7 raw units of', '<b>not proven here</b>', '(signature checked)', 'Relayed call', '3 more are not shown', 'at least ']) assert(paid.includes(word), word);
const own = ui.txHtml({network: 'ethereum', sponsored: {}, user_operations: [{...op, gas_payer: 'account', calls: null, moves: null}, {...op, gas_payer: 'sender', calls: [], calls_total: 0, moves: [], moves_total: 0}, {...op, verified: false, gas_payer: null}]});
for (const word of ['the account itself', 'paid nothing back', 'as this contract reports', 'not read:', 'Tokens moved while it ran:</span> unknown', 'none for this account']) assert(own.includes(word), word);
assert(ui.txHtml({network: 'ethereum', authorizations: {items: [{sponsored: true, effect: 'x', chain_id: '1'}, {sponsored: false, effect: 'x', chain_id: '1'}]}}).match(/another account|the signer</g).length === 2);
// S4.13.03: a beneficiary found in a wrapped handleOps call says how it was matched.
const wrapped = ui.txHtml({network: 'ethereum', sponsored: {}, user_operations: [{...op, beneficiary: '0xbe', beneficiary_basis: 'handleOps call inside another contract call, matched by ' + bad}]});
assert(wrapped.includes('handleOps call inside another contract call') && !wrapped.includes(bad));
assert(!ui.txHtml({network: 'ethereum', sponsored: {}, user_operations: [{...op, beneficiary: null, beneficiary_basis: 'x'}]}).includes('<small class="hint">x</small>'));
console.log('smart account UI ok');
