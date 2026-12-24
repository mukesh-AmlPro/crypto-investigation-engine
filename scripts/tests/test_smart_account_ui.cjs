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
console.log('smart account UI ok');
