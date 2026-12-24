'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = f => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s).replace(/</g, '&lt;');

test('workload marks overdue work, unassigned work and accounts that cannot sign in', () => {
  const ctx = {escapeHtml: esc, table: (h, rows) => h.join('|') + rows.map(r => r.join('|')).join('\n'), document: {addEventListener() {}}, window: {addEventListener() {}}, setInterval() {}, $: () => null};
  vm.runInNewContext(read('controlcentre.js'), ctx);
  const none = {open_cases: 0, pending_review: 0, high_priority_cases: 0, open_tasks: 0, overdue_tasks: 0, open_alerts: 0, overdue_alerts: 0};
  const html = ctx.controlCentreUx.workloadHtml({note: 'n', people: [{...none, name: '<b>A', overdue_alerts: 2}], unassigned: {...none, open_tasks: 1}, unattended: [{name: 'Gone'}]});
  assert.match(html, /&lt;b>A/); assert.match(html, /<b>2<\/b>/); assert.match(html, /No current holder/); assert.match(html, /can no longer sign in: Gone/);
});

test('the limited-history notice is shown only when there is one and is escaped', () => {
  const src = read('intel.js'), at = src.indexOf('function historyNotice'), ctx = {esc};
  vm.runInNewContext(src.slice(at, src.indexOf('\n', at)), ctx);
  assert.equal(ctx.historyNotice(null), '');
  assert.match(ctx.historyNotice({text: '<i>'}), /Limited history\.<\/b> &lt;i>/);
});
