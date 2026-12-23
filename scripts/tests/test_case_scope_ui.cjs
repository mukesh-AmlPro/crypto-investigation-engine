const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function ui() {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/case-members.js'), 'utf8'), ctx);
  return ctx.caseMembersUi;
}

const v2 = {id: 'v2', version: 2, engagement: 'victim_recovery_support', client_reference: '<b>ENG</b>', created_at: '2026-12-20T10:00:00Z',
  created_by: 'a@example.test', networks: ['ethereum', 'tron'], period_from: '2026-10-01', period_to: null,
  questions: ['Where did <script>x</script> go?'], in_scope: ['Victim wallet'], out_of_scope: [], deliverables: ['forensic_report', 'loss_schedule'],
  limitations: 'Public data only <i>here</i>', changed: ['networks', 'period_from'], change_reason: 'Earlier payment found', acknowledgement: null};
const v1 = {id: 'v1', version: 1, created_at: '2026-12-01T10:00:00Z', created_by: 'a@example.test', changed: [], change_reason: '',
  acknowledgement: {acknowledged_on: '2026-12-02', method: 'email'}};

test('scope view shows version, coverage gaps, deliverables and escapes recorded text', () => {
  const html = ui().scopeHtml({note: 'does not contact the client', networks_available: ['bitcoin', 'ethereum', 'tron'], current: v2, versions: [v2, v1],
    coverage: {within_scope: false, links_without_network: 1,
      links_outside_scope: [{kind: 'transaction', network: 'polygon', reference: '0x<b>1</b>'}],
      losses_outside_scope: [{occurred_on: '2026-09-01', asset: 'ETH', network: 'ethereum', reasons: ['before_period']}],
      deliverables: [{deliverable: 'forensic_report', records: 0, status: 'no_record_yet'}, {deliverable: 'loss_schedule', records: 2, status: 'record_present'}]}});
  assert.match(html, /<b>V2<\/b> · Victim recovery support · ref &lt;b&gt;ENG&lt;\/b&gt;/);
  assert.match(html, /client acknowledgement not recorded/);
  assert.match(html, /period 2026-10-01 to open/);
  assert.match(html, /Where did &lt;script&gt;x&lt;\/script&gt; go\?/);
  assert.match(html, /Public data only &lt;i&gt;here&lt;\/i&gt;/);
  assert.doesNotMatch(html, /<script>|<i>here|<b>ENG|<b>1<\/b>/);
  assert.match(html, /items outside the scope need a wider scope or an explanation/);
  assert.match(html, /1 linked item\(s\) have no network/);
  assert.match(html, /transaction 0x&lt;b&gt;1&lt;\/b&gt; on polygon: network not in scope/);
  assert.match(html, /Loss 2026-09-01 ETH on ethereum: before the scope period/);
  assert.match(html, /Forensic report \(no record yet\) · Loss schedule \(2 record\(s\)\)/);
  assert.match(html, /V1 · 2026-12-01 by a@example.test · acknowledged 2026-12-02/);
  assert.match(html, /V2 changed networks, period start: Earlier payment found/);
  assert.match(html, /<option value="ethereum" selected>/);
  assert.match(html, /<option value="bitcoin">/);
  assert.match(html, /data-scope-deliverable="loss_schedule" checked/);
  assert.match(html, /data-role="s-reason"/);
  assert.match(html, /Save as V3/);
  assert.match(html, /data-role="scope-ack-form" data-version="v2"/);
});

test('empty scope shows only the first-version form', () => {
  const html = ui().scopeHtml({current: null, versions: [], coverage: null, networks_available: ['bitcoin']});
  assert.match(html, /No scope recorded yet/);
  assert.match(html, /Save scope V1/);
  assert.doesNotMatch(html, /data-role="s-reason"|scope-ack-form/);
});

test('acknowledged current version hides the acknowledgement form', () => {
  const html = ui().scopeHtml({current: {...v2, acknowledgement: {acknowledged_on: '2026-12-21', method: 'signed_engagement_letter'}}, versions: [], coverage: null});
  assert.match(html, /client acknowledged 2026-12-21 \(signed engagement letter, recorded by the team\)/);
  assert.doesNotMatch(html, /scope-ack-form/);
});

test('scope body splits lines and omits empty optional fields', () => {
  const vals = {'s-eng': 'internal_review', 's-questions': 'First question?\n\n  Second question? ', 's-limits': 'Public data only.', 's-in': '', 's-out': 'Identity'};
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ui().scopeBody(r => vals[r] || '', ['bitcoin'], ['forensic_report']))),
    {engagement: 'internal_review', questions: ['First question?', 'Second question?'], networks: ['bitcoin'], deliverables: ['forensic_report'],
      limitations: 'Public data only.', in_scope: [], out_of_scope: ['Identity']});
});
