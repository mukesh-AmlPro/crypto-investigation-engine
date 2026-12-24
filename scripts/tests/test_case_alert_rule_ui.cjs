'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = name => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/', name), 'utf8');
const ctx = {};
vm.runInNewContext(read('case-alert-rule.js'), ctx);
const ui = ctx.caseAlertRuleUi;
const view = extra => ({closed: false, can_edit: true, can_acknowledge: true, rule: null, defaults: {critical: 4, high: 24}, people: ['a@x', '<p>@x'], alerts: [], note: 'n', ...extra});
const alert = {id: '1', title: '<img>', severity: 'high', status: 'open', created_at: '2026-01-01T00:00:00', escalation: {due_at: '2026-01-01T04:00:00', overdue: true}};

test('the rule, its person and the defaults are stated, with text escaped', () => {
  assert.match(ui.html(view()), /Default deadlines apply: critical 4 h, high 24 h/);
  const rule = {ack_hours: 2, min_severity: 'medium', person_email: 'a@x', person_can_open: true, updated_by: 'b', updated_at: '2026-01-01T00:00:00'};
  const html = ui.html(view({rule, alerts: [alert]}));
  assert.match(html, /medium severity or higher within <b>2 h<\/b>\. Then tell <b>a@x<\/b>\./);
  assert.match(html, /overdue since 2026-01-01 04:00 UTC/);
  assert.match(html, /data-ack-alert="1"/);
  assert.doesNotMatch(html, /<img>|<p>@x/);
  assert.match(ui.html(view({rule: {...rule, person_can_open: false}})), /can no longer open the case and will not be told/);
});

test('readers get no controls and a closed case says it does not escalate', () => {
  const html = ui.html(view({can_edit: false, can_acknowledge: false, closed: true, alerts: [alert]}));
  assert.doesNotMatch(html, /<form|<button/);
  assert.match(html, /closed, so its alerts do not escalate/);
});

test('the case page loads the panel', () => {
  assert.match(read('index.html'), /case-alert-rule\.js/);
  assert.match(read('case-members.js'), /caseAlertRuleUi\?\.load\(id, panel\)/);
});
