// S5.12.04: waiting operations of one timelock on the DAO governance card. Invented data only.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/governance.js'), 'utf8');
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const context = {escapeHtml, document: {addEventListener() {}}, fmtTime: v => v, addrLink: (net, a, label) => `<button>${escapeHtml(label)}</button>`,
  txLink: (net, h) => `<button data-tx="${escapeHtml(h)}">${escapeHtml(h)}</button>`};
runInNewContext(source, context);
const {pendingHtml} = context.governanceUi;
const evil = '<img src=x onerror=alert(1)>';

test('waiting operations show state, earliest time, calls and an incomplete read', () => {
  const html = pendingHtml({network: 'ethereum', waiting_count: 1, operations_seen: 3, complete: false, notes: ['Only blocks from 500 on were read.', evil], note: 'Not proof.',
    items: [{operation: '0x' + 'f'.repeat(64), style: 'OpenZeppelin TimelockController', state_now: 'waiting or ready', ready_at: '2027-01-02', minimum_delay_seconds: 172800,
      planned_tx: '0x1', calls: [{function: 'grantRole(bytes32,address)', target: '0x' + 'a'.repeat(40), value_wei: '0', arguments: '0x12'}], calls_omitted: 2}]});
  assert.match(html, /1 waiting operation<\/b> of 3 seen · <b>INCOMPLETE<\/b>/);
  assert.match(html, /Can run from:<\/span> 2027-01-02/);
  assert.match(html, /Minimum wait:<\/span> 2 days/);
  assert.match(html, /grantRole\(bytes32,address\)/);
  assert.match(html, /2 more calls are not shown/);
  assert.doesNotMatch(html, /<img/);
});

test('nothing waiting is said plainly and the form is wired', () => {
  const html = pendingHtml({network: 'ethereum', waiting_count: 0, operations_seen: 0, complete: true, notes: [], note: 'n', items: []});
  assert.match(html, /0 waiting operations<\/b> of 0 seen · full event history read/);
  assert.ok(source.includes("/timelock/${encodeURIComponent(address)}/pending") && source.includes('id="tlForm"'));
});
