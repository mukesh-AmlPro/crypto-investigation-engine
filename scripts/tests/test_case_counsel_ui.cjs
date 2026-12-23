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

const open = {status: 'accepted', open: true, waiting_on: 'counsel', follow_up_due_on: '2026-12-01', overdue_days: 5, references: ['SYN-1', '<b>M</b>']};

test('counsel referrals show consent, shared exhibits, withdrawn-exhibit warning and escape recorded text', () => {
  const html = ui().counselHtml({note: 'AMLPro gives no legal advice', exhibits: [{number: 2, label: 'EX-002', title: '<u>Statement</u>'}], items: [
    {id: 'c1', counsel: '<i>Firm</i>', purpose: 'civil_recovery', jurisdiction: 'GB', referred_on: '2026-11-01', consent_on: '2026-10-30', consent_method: 'signed_letter',
      shared_exhibits: [{label: 'EX-001', title: 'Loss tx', withdrawn_since_shared: true}], state: open,
      updates: [{occurred_on: '2026-11-03', kind: 'accepted', summary: '<script>x</script>', reference: ''}]},
    {id: 'c2', counsel: 'Advocates', purpose: 'advice', referred_on: '2026-11-05', consent_on: '2026-11-05', consent_method: 'email', shared_exhibits: [],
      state: {status: 'information_requested', open: true, waiting_on: 'case_team', references: [], overdue_days: 0}, updates: []},
    {id: 'c3', counsel: 'Old', purpose: 'other', referred_on: '2026-10-01', consent_on: '2026-10-01', consent_method: 'other', withdraw_reason: 'wrong case', shared_exhibits: [],
      state: {status: 'withdrawn', open: false, references: [], overdue_days: 0}, updates: []}],
    summary: {open: 2, closed: 0, reply_needed: [{referral_id: 'c2'}], follow_up_overdue: [{referral_id: 'c1'}],
      tell_counsel_exhibit_withdrawn: [{referral_id: 'c1', counsel: '<i>Firm</i>', exhibits: ['EX-001']}]}});
  assert.match(html, /Accepted · follow up overdue by 5 day\(s\)/);
  assert.match(html, /Information requested · reply needed from the case team/);
  assert.match(html, /client consent 2026-10-30 by Signed letter/);
  assert.match(html, /Exhibits shared: EX-001 Loss tx <b>\(withdrawn since\)<\/b>/);
  assert.match(html, /Tell counsel: &lt;i&gt;Firm&lt;\/i&gt; was sent EX-001/);
  assert.match(html, /<option value="2">EX-002 &lt;u&gt;Statement&lt;\/u&gt;<\/option>/);
  assert.match(html, /&lt;script&gt;x&lt;\/script&gt;/);
  assert.match(html, /ref SYN-1, &lt;b&gt;M&lt;\/b&gt;/);
  assert.doesNotMatch(html, /<script>|<i>Firm|<b>M<|<u>Statement/);
  assert.match(html, /data-counsel-withdraw="c1"/);
  assert.doesNotMatch(html, /data-counsel-withdraw="c3"/);
  assert.match(html, /withdrawn: wrong case/);
  assert.match(html, /<option value="c2">/);
  assert.doesNotMatch(html, /<option value="c3">/);
});

test('empty counsel list shows the record form without exhibit picker or update form', () => {
  const html = ui().counselHtml({items: [], summary: {}});
  assert.match(html, /No counsel referrals recorded yet/);
  assert.match(html, /data-role="counsel-form"/);
  assert.doesNotMatch(html, /data-role="c-exhibits"/);
  assert.doesNotMatch(html, /data-role="counsel-update-form"/);
});

test('counsel bodies carry consent and exhibit numbers, omitting empty optional fields', () => {
  const vals = {'c-name': 'Firm', 'c-purpose': 'advice', 'c-date': '2026-11-02', 'c-consent': '2026-11-01', 'c-method': 'email', 'c-days': '14', 'c-jur': 'gb'};
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ui().counselBody(r => vals[r] || '', ['1', '3']))),
    {counsel: 'Firm', purpose: 'advice', referred_on: '2026-11-02', consent_on: '2026-11-01', consent_method: 'email', follow_up_days: 14, jurisdiction: 'GB', exhibits: [1, 3]});
  assert.strictEqual(JSON.parse(JSON.stringify(ui().counselBody(r => vals[r] || '', []))).exhibits, undefined);
  const u = {'cu-date': '2026-11-03', 'cu-kind': 'accepted', 'cu-summary': 'Engagement letter'};
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ui().counselUpdateBody(r => u[r] || ''))),
    {occurred_on: '2026-11-03', kind: 'accepted', summary: 'Engagement letter'});
});
