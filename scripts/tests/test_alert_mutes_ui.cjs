'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const read = name => require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/', name), 'utf8');
const vm = require('node:vm');
const source = read('monitoring.js');
const esc = value => String(value).replaceAll('<', '&lt;');
const outcomes = source.slice(source.indexOf('  const OUTCOMES = {'), source.indexOf('  function showResolveForm('));
const ctx = {e: esc, fmtTime: value => 'T' + value, sevClass: () => '', addrLink: () => '', assigneeSelect: () => '',
  flaggedSummary: () => '', behaviourExplanation: () => '', confirmationSummary: () => '', chainCheckHtml: () => '', alertTransaction: () => ''};
vm.runInNewContext(outcomes.replaceAll('  const ', 'var '), ctx);
vm.runInNewContext(source.slice(source.indexOf('function escalationBadge'), source.indexOf('}', source.indexOf('Create case</button>`) +'))) + '}', ctx);
vm.runInNewContext(source.slice(source.indexOf('function muteFormHtml'), source.indexOf('async function loadMutes')), ctx);

test('only low and medium wallet alerts offer a mute', () => {
  const row = (severity, alert_type) => ctx.alertRow({id: 'a', severity, alert_type, status: 'open', title: 't'}).join('');
  assert.match(row('low', 'new_counterparty'), /data-act="mute"/);
  assert.match(row('medium', 'velocity_spike'), /data-act="mute"/);
  for (const [severity, type] of [['high', 'flagged_inflow'], ['critical', 'sanctions_match'], ['medium', 'coverage_gap'], ['medium', 'domain_changed']])
    assert.doesNotMatch(row(severity, type), /data-act="mute"/);
});

test('the mute form needs a reason and an end; active mutes show both and escape text', () => {
  assert.match(ctx.muteFormHtml('a'), /name="days"[\s\S]*name="reason"[^>]*required/);
  assert.equal(ctx.mutesHtml([]), '');
  const html = ctx.mutesHtml([{watch_id: 'w', alert_type: 'new_counterparty', network: 'bitcoin', address: 'tb1', muted_until: '9', reason: '<b>', created_by: 'me', muted_alerts: 3}]);
  assert.match(html, /new counterparty.*until T9\. &lt;b> \(me\)\. 3 muted so far/);
  assert.match(html, /data-unmute="w" data-unmute-type="new_counterparty"/);
});

test('sanctions badges are green only for a real negative result', () => {
  const intel = read('intel.js'), start = intel.indexOf('function sancClass');
  const c = {};
  vm.runInNewContext(intel.slice(start, intel.indexOf('\n', start)), c);
  for (const good of ['No match found', 'No direct exposure found in sample']) assert.equal(c.sancClass(good), 'badge b-ok');
  for (const bad of ['Confirmed sanctions address match', 'Potential match', 'Direct exposure']) assert.equal(c.sancClass(bad), 'badge b-bad');
  for (const open of ['Unknown', 'Insufficient data', 'Not screened yet', '—', '', undefined]) assert.equal(c.sancClass(open), 'badge b-warn');
});

test('wide coverage tables scroll inside their box', () => {
  assert.match(read('enterprise.css'), /table\.xv-heat,table\.xv-mini\{min-width:0\}#wCoverage\{overflow-x:auto\}/);
});

test('overdue and escalated alerts are marked, and escalation is offered once', () => {
  const row = (escalation, status = 'open') => ctx.alertRow({id: 'a', severity: 'high', alert_type: 'flagged_inflow', status, title: 't', escalation}).join('');
  assert.match(row({overdue: true, due_at: '5'}), /Overdue since T5/);
  assert.match(row({escalated_at: 'x', kind: 'manual', by: '<b>', reason: 'r'}), /Escalated by &lt;b>/);
  assert.match(row({escalated_at: 'x', kind: 'overdue'}), /data-act="escalate"/);
  assert.doesNotMatch(row({escalated_at: 'x', kind: 'manual', by: 'm'}), /data-act="escalate"/);
  assert.doesNotMatch(row({}, 'resolved'), /data-act="escalate"/);
});

test('closing an alert asks for an outcome and a reason (M03-09)', () => {
  const form = ctx.resolveFormHtml('a"1');
  assert.match(form, /data-resolve-form=/);
  assert.match(form, /name="outcome" required/);
  assert.match(form, /name="reason" minlength="5" maxlength="1000" required/);
  for (const kind of ['confirmed', 'false_positive', 'undetermined']) assert.ok(form.includes(`value="${kind}"`), kind);
  assert.match(source, /if \(act === 'resolved' && \(currentAlertItems\.find\(a => a\.id === id\) \|\| \{\}\)\.severity !== 'low'\) return showResolveForm\(id\);/);
  assert.match(source, /Object\.assign\(changes, \{outcome, reason\}\)/);
});

test('an alert shows why it has its severity, its rules and every outcome', () => {
  const html = ctx.alertRow({id: 'a', severity: 'medium', alert_type: 'x', status: 'resolved', title: 't', why_this_severity: 'A <pattern>.', rule_version: 'abc123',
    outcomes: [{outcome: 'false_positive', reason: 'own <wallet>', set_by: 'me', set_at: '1'}, {outcome: 'confirmed', reason: 'second look', set_by: 'you', set_at: '2'}]}).join('');
  assert.match(html, /<b>Why medium:<\/b> A &lt;pattern>\. Rules version abc123\./);
  assert.match(html, /False positive: nothing of concern\.<\/b> own &lt;wallet> \(me, T1\)[\s\S]*Confirmed: it needed the review\.<\/b> second look \(you, T2\)/);
  assert.match(html, /data-act="record">Save as a record/);
});
