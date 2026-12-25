// S3.16: the Bitcoin group on the related-wallets card. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const link = (net, a) => `<button>${escapeHtml(a)}</button>`, evil = '<img src=x onerror=alert(1)>';
const context = {escapeHtml, addrLink: link, txLink: link, short: v => String(v).slice(0, 12), fmtTime: v => v, document: {addEventListener() {}}};
runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/clusters.js'), 'utf8'), context);
const {profileHtml} = context.clusterUi;
const profile = {correction_version: 1, latest_version: 1, corrections: [{version: 1, tx_hash: evil, action: 'exclude', reason: evil, created_by: evil, created_at: evil}], excluded_transactions: [evil], possible_change: [{address: evil, tx_hash: evil}],
  same_form_outputs: [{address: evil, tx_hash: evil}], not_joined: [{address: evil, evidence: [{tx_hash: evil, reason: 'possible_coinjoin'}, {tx_hash: evil, reason: evil}]}], label_warnings: [evil], rules: {a: evil}};
const d = {candidates: [{address: evil, evidence: [{tx_hash: evil}], evidence_against: [{tx_hash: evil, reason: 'excluded_by_a_person'}]}], entity_profile: profile};
let html = profileHtml('bitcoin', d);
assert.doesNotMatch(html, /<img|undefined|NaN/);
assert.match(html, /does not say who owns/);
assert.match(html, /possibly a CoinJoin/);
assert.match(html, /is in the group, but also met in/);
assert.match(html, /Leave out/);
assert.match(html, /Put back/);
assert.match(html, /data-cluster-version="0"/);
html = profileHtml('bitcoin', {candidates: [], entity_profile: {...profile, correction_version: 0, corrections: [], not_joined: [], label_warnings: [], possible_change: [], same_form_outputs: []}});
assert.match(html, /an older version/);
assert.doesNotMatch(html, /wClusterFix"/, 'an older version cannot be corrected');
assert.equal(profileHtml('ethereum', {candidates: []}), '');
console.log('cluster profile UI checks passed');
