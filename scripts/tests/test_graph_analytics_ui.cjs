// S3.18: connections of a saved graph. TEST FIXTURE data only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])), evil = '<img src=x onerror=alert(1)>';
const context = {escapeHtml, addrLink: (n, a, l) => `<button>${escapeHtml(l)}</button>`, fmtTime: v => v, document: {addEventListener() {}}};
runInNewContext(read('graphanalytics.js'), context);
const node = {id: evil, address: evil, label: evil, network: evil, betweenness: null, paid_by: 1, paid_to: 2, transfers: 3};
const d = {investigation_id: evil, saved_at: evil, addresses: 3, transfers: 3, missing: [evil], central: [node, {...node, network: null, label: null, betweenness: 0.5}], windows: [{from: evil, to: evil, addresses: 0, transfers: 0, top: []}, {from: 'a', to: 'b', addresses: 1, transfers: 1, top: [node]}],
  communities: [{size: 60, members: [node], members_omitted: 59}], communities_total: 4, modularity: null, methods: {degree: evil, betweenness: evil, communities: evil, modularity: evil}, limits: [evil]};
let html = context.graphAnalyticsUi.html(d);
assert.doesNotMatch(html, /<img|undefined|NaN/);
assert.match(html, /not calculated/);
assert.match(html, /Modularity: unknown/);
assert.match(html, /3 smaller groups are not shown/);
html = context.graphAnalyticsUi.html({...d, windows: [], communities: [], communities_total: 0, missing: []});
assert.match(html, /No group of two or more/);
assert.match(read('intel.js'), /data-inv-analytics=/);
assert.match(read('index.html'), /graphanalytics\.js/);
console.log('graph analytics UI checks passed');
