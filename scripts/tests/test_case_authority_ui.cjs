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

const open = {status: 'acknowledged', open: true, waiting_on: 'authority', follow_up_due_on: '2026-12-01', overdue_days: 22, references: ['SYN-1', '<b>FIR</b>']};

test('authority referrals show status, who the next step waits on, and escape recorded text', () => {
  const html = ui().authorityHtml({note: 'AMLPro does not file', items: [
    {id: 'r1', authority: '<i>Cell</i>', kind: 'cybercrime_unit', jurisdiction: 'IN', submitted_on: '2026-11-01', channel: 'Portal', state: open,
      updates: [{occurred_on: '2026-11-03', kind: 'acknowledged', summary: '<script>x</script>', reference: ''}]},
    {id: 'r2', authority: 'Regulator', kind: 'regulator', submitted_on: '2026-11-05', state: {status: 'information_requested', open: true, waiting_on: 'case_team', references: [], overdue_days: 0}, updates: []},
    {id: 'r3', authority: 'Old', kind: 'police', submitted_on: '2026-10-01', withdraw_reason: 'wrong case', state: {status: 'withdrawn', open: false, references: [], overdue_days: 0}, updates: []}],
    summary: {open: 2, closed: 0, reply_needed: [{referral_id: 'r2'}], follow_up_overdue: [{referral_id: 'r1'}]}});
  assert.match(html, /Acknowledged · follow up overdue by 22 day\(s\)/);
  assert.match(html, /Information requested · reply needed from the case team/);
  assert.match(html, /1 waiting on the case team/);
  assert.match(html, /1 follow-up overdue/);
  assert.match(html, /&lt;i&gt;Cell&lt;\/i&gt;/);
  assert.match(html, /&lt;script&gt;x&lt;\/script&gt;/);
  assert.match(html, /ref SYN-1, &lt;b&gt;FIR&lt;\/b&gt;/);
  assert.doesNotMatch(html, /<script>|<i>Cell|<b>FIR/);
  assert.match(html, /data-authority-withdraw="r1"/);
  assert.doesNotMatch(html, /data-authority-withdraw="r3"/);
  assert.match(html, /withdrawn: wrong case/);
  assert.match(html, /<option value="r1">/);
  assert.match(html, /<option value="r2">/);
  assert.doesNotMatch(html, /<option value="r3">/);
});

test('empty referral list shows the record form but no update form', () => {
  const html = ui().authorityHtml({items: [], summary: {}});
  assert.match(html, /No referrals recorded yet/);
  assert.match(html, /data-role="authority-form"/);
  assert.doesNotMatch(html, /data-role="authority-update-form"/);
});

test('referral and update bodies omit empty optional fields', () => {
  const vals = {'a-name': 'Cell', 'a-kind': 'police', 'a-date': '2026-11-01', 'a-days': '14', 'a-jur': 'in'};
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ui().authorityBody(r => vals[r] || ''))),
    {authority: 'Cell', kind: 'police', submitted_on: '2026-11-01', follow_up_days: 14, jurisdiction: 'IN'});
  const u = {'u-date': '2026-11-02', 'u-kind': 'acknowledged', 'u-summary': 'Email received'};
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ui().authorityUpdateBody(r => u[r] || ''))),
    {occurred_on: '2026-11-02', kind: 'acknowledged', summary: 'Email received'});
});
