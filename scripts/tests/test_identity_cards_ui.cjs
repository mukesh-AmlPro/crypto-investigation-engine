// S4.11, S7.15.06: the cards of identitycards.js. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createContext, runInContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const elements = {}, $ = id => elements[id] = elements[id] || {value: '', innerHTML: '', textContent: ''}, asked = [], evil = '<img src=x onerror=alert(1)>';
const context = createContext({escapeHtml, $, document: {addEventListener() {}, querySelectorAll: () => []}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`, api: async url => { asked.push(url); throw Error(evil); }});
runInContext(read('protocolchecks.js'), context);
runInContext(read('identitycards.js'), context);
const {tokenHtml, p2pHtml} = context.identityCardsUi, {run} = context.protocolChecksUi, A = '0x' + 'a'.repeat(40);
const safe = html => { assert.doesNotMatch(html, /<img/); assert.doesNotMatch(html, /undefined|NaN|\[object/); return html; };
const end = {network: 'ethereum', address: A, notes: [evil], source: evil, retrieved_at: 'now'};

// ---- tokens
const maker = {address: A, how: evil, transactions_before: 0, facts: {labels: [{label: evil, classification: 'c', source: 's'}], sanctions: evil}};
const token = {...end, name: evil, symbol: evil, standard: 'ERC-20 token', created: {block: 5, time: 'then', days: 2.5}, maker, recognised: null, similar: [], signs: [{sign: evil, ordinary: evil}], not_read: [evil], sanctions_checked: true};
let html = safe(tokenHtml(token));
assert.match(html, /2\.5 days ago/);
assert.match(html, /Ordinary explanation: &lt;img/, 'a sign never stands without its explanation');
assert.match(html, /had sent 0 transaction/);
assert.match(html, /Not read, so unknown/);
html = safe(tokenHtml({...token, name: null, symbol: null, signs: [], not_read: [], maker: null, created: {block: null, time: null, days: null}}));
assert.match(html, /does not show that the token is genuine/);
assert.match(html, /Made by:<\/span> unknown/);
assert.match(safe(tokenHtml({...token, sanctions_checked: false})), /Sanctions list: not checked/);
html = safe(tokenHtml({...token, signs: [], recognised: {symbol: evil, by: evil, list: evil}}));
assert.match(html, /Not looked for/);
assert.doesNotMatch(html, /safe|scam|fake/i);

// ---- person-to-person trading
const fact = {fact: evil, value: evil, limit: evil, fits: true}, p2p = {...end, statement: evil, facts: [fact, {...fact, fits: false}, {...fact, fits: null}], own_service: [evil], stablecoin_transfers: 30, with_services: 2, first: 'a', last: 'b', whole_history: false, history_problem: null, also_explained_by: [evil]};
html = safe(p2pHtml(p2p));
for (const word of [/>fits</, /does not fit/, />unknown</, /newest part only/, /known service/, /What else explains/]) assert.match(html, word);
html = safe(p2pHtml({...p2p, facts: [], own_service: [], first: null, last: null, whole_history: true}));
assert.doesNotMatch(html, /<table/, 'too few transfers show no result');
assert.doesNotMatch(html, /P2P trader|is a trader|low risk/i);

(async () => {
  for (const [kind, value] of [['token-identity', A], ['p2p-indicators', 'TXYZ']]) {
    $(kind + 'Net').value = 'tron'; $(kind + 'Address').value = value; await run(kind); safe($(kind + 'Out').innerHTML);
  }
  assert.deepEqual(asked, [`/api/v1/intel/token-identity/tron/${A}`, '/api/v1/intel/p2p-indicators/tron/TXYZ']);
  assert.match(read('index.html'), /protocolchecks\.js.*identitycards\.js/);
  console.log('identity card UI checks passed');
})().catch(err => { console.error(err); process.exit(1); });
