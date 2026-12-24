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

const options = {networks: ['bitcoin', 'ethereum', 'tron']};
const v2 = {id: 'v2', version: 2, incident_type: 'romance_investment_scam', reported_by: 'victim', authority_basis: 'other',
  authority_note: 'Court <b>order</b>', client_reference: '<i>SYN-1</i>', first_contact_channel: 'dating_app', first_contact_on: '2026-09-01',
  first_payment_on: '2026-10-01', last_payment_on: '2026-12-01', discovered_on: '2026-11-20', payment_methods: ['own_wallet_transfer'],
  networks_mentioned: ['tron'], reported_elsewhere: 'yes', prior_reports: [{body: 'national_cybercrime_portal', reference: 'ACK<1>', reported_on: '2026-11-22'}],
  narrative: 'Met on an app <script>x</script> and paid USDT', created_at: '2026-12-20T10:00:00Z', created_by: 'a@example.test',
  changed: ['last_payment_on'], change_reason: 'Later payment found'};
const v1 = {id: 'v1', version: 1, created_at: '2026-12-01T10:00:00Z', created_by: 'a@example.test', changed: [], change_reason: ''};

test('intake view shows the record, follow-up prompts and escapes client text', () => {
  const html = ui().intakeHtml({note: 'unverified, not a finding', options, current: v2, versions: [v2, v1],
    checks: {follow_up_needed: true, no_loss_entries: false, payments_after_discovery: true, missing_details: ['first_contact_on'],
      losses_outside_payment_period: [{occurred_on: '2026-09-15', asset: 'USDT', reasons: ['before_first_payment']}],
      networks_not_mentioned: [{kind: 'loss_entry', network: 'ethereum'}, {kind: 'wallet', network: 'bitcoin'}]}});
  assert.match(html, /<b>V2<\/b> · Romance investment scam · reported by Victim · authority: Other \(describe\) \(Court &lt;b&gt;order&lt;\/b&gt;\) · ref &lt;i&gt;SYN-1&lt;\/i&gt;/);
  assert.match(html, /First contact: Dating app on 2026-09-01 · payments 2026-10-01 to 2026-12-01 · discovered 2026-11-20/);
  assert.match(html, /Reported elsewhere: National cybercrime portal ref ACK&lt;1&gt; on 2026-11-22/);
  assert.match(html, /Client's account \(unverified, as told\)<\/b>: Met on an app &lt;script&gt;x&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>|<b>order|<i>SYN|ACK<1>/);
  assert.match(html, /questions to ask before relying on the intake/);
  assert.match(html, /Loss 2026-09-15 USDT: before the first reported payment/);
  assert.match(html, /Loss entry on ethereum: network the client did not mention/);
  assert.match(html, /wallet on bitcoin: network the client did not mention/);
  assert.match(html, /Payments reported after the loss was discovered/);
  assert.match(html, /Not given yet: first contact date/);
  assert.match(html, /V1 · 2026-12-01 by a@example.test/);
  assert.match(html, /V2 changed last payment date: Later payment found/);
  assert.match(html, /<option value="tron" selected>/);
  assert.match(html, /data-intake-pay="own_wallet_transfer" checked/);
  assert.match(html, /data-role="i-reason"/);
  assert.match(html, /Save as V3/);
  assert.match(html, /no names, phone numbers, e-mails, ID numbers or seed phrases/);
});

test('empty intake shows only the first-version form', () => {
  const html = ui().intakeHtml({current: null, versions: [], checks: null, options});
  assert.match(html, /No client intake recorded yet/);
  assert.match(html, /Save intake V1/);
  assert.doesNotMatch(html, /data-role="i-reason"|Follow-up with the client/);
  assert.equal((html.match(/data-intake-report=/g) || []).length, 3);
});

test('intake body sends prior reports only when reported elsewhere, and only filled fields', () => {
  const vals = {'i-type': 'investment_scam', 'i-by': 'company', 'i-auth': 'company_authorisation', 'i-channel': 'website',
    'i-reported': 'no', 'i-narrative': 'Client paid a fake platform twice', 'i-first': '2026-10-01'};
  const get = r => vals[r] || '';
  const reports = [{body: 'police', reference: 'R1', reported_on: ''}, {body: '', reference: '', reported_on: ''}];
  const body = ui().intakeBody(get, ['tron'], ['crypto_atm'], reports);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(body)), {incident_type: 'investment_scam', reported_by: 'company', authority_basis: 'company_authorisation',
    first_contact_channel: 'website', payment_methods: ['crypto_atm'], networks_mentioned: ['tron'], reported_elsewhere: 'no',
    narrative: 'Client paid a fake platform twice', prior_reports: [], first_payment_on: '2026-10-01'});
  vals['i-reported'] = 'yes';
  const yes = ui().intakeBody(get, [], ['crypto_atm'], reports);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(yes.prior_reports)), [{body: 'police', reference: 'R1'}]);
});
