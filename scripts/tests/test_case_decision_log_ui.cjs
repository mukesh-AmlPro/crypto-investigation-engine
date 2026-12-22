'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.resolve(__dirname, '../../frontend/case-decision-log.js'), 'utf8');
const sandbox = {URLSearchParams};
sandbox.globalThis = sandbox;
vm.runInNewContext(source, sandbox);
const ui = sandbox.caseDecisionLogUi;
const choices = ['No further action', 'Monitor', 'Escalate internally'];

test('closure guidance requires the latest analyst decision and independent designated approval', () => {
  const data = {status:'open', reviewer_user_id:'r'};
  const approved = {origin:'analyst', actor_user_id:'a', review_status:'approved', review:{reviewer_user_id:'r'}};
  assert.equal(ui.closureHint(data, approved), '');
  assert.equal(ui.closureHint(data, undefined), '');
  const pending = {...approved, review_status:'pending', review:null};
  assert.equal(ui.closureHint({...data, status:'closed'}, pending), '');
  assert.match(ui.closureHint(data, pending), /approve the latest decision/);
  for (const reviewer_user_id of [null, 'a'])
    assert.match(ui.closureHint({...data, reviewer_user_id}, pending), /designate a reviewer/);
  assert.match(ui.closureHint({...data, reviewer_user_id:'other'}, approved), /new decision/);
  for (const change of [{origin:'legacy_snapshot'}, {actor_user_id:null}, {review_status:'returned'}])
    assert.match(ui.closureHint(data, {...approved, ...change}), /new analyst decision/);
});

test('decision and review endpoints encode case and decision identifiers', () => {
  assert.equal(ui.decisionsUrl('case/a ?'), '/api/v1/cases/case%2Fa%20%3F/decisions');
  assert.equal(ui.submitUrl('case/a'), '/api/v1/cases/case%2Fa/decisions');
  assert.equal(ui.reviewUrl('case/a', 'decision/1'), '/api/v1/cases/case%2Fa/decisions/decision%2F1/review');
});

test('decision payload accepts only a server-returned choice and substantive bounded rationale', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(ui.decisionPayload('Monitor', '  Review the activity again.  ', choices))),
    {decision:'Monitor', rationale:'Review the activity again.'});
  assert.throws(() => ui.decisionPayload('Invented decision', 'A valid rationale.', choices), /returned by the server/);
  assert.throws(() => ui.decisionPayload('Monitor', 'four', choices), /5–5,000/);
  assert.throws(() => ui.decisionPayload('Monitor', 'x'.repeat(5001), choices), /5–5,000/);
  assert.throws(() => ui.decisionPayload('Monitor', 'enough text', []), /returned by the server/);
});

test('review payload is limited to approved or returned with a required bounded rationale', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(ui.reviewPayload('approved', '  Evidence and rationale reviewed.  '))),
    {outcome:'approved', rationale:'Evidence and rationale reviewed.'});
  assert.deepEqual(JSON.parse(JSON.stringify(ui.reviewPayload('returned', 'Please clarify the cited evidence.'))),
    {outcome:'returned', rationale:'Please clarify the cited evidence.'});
  assert.throws(() => ui.reviewPayload('dismissed', 'A sufficiently long reason.'), /approved or returned/);
  assert.throws(() => ui.reviewPayload('approved', '  '), /5–5,000/);
  assert.throws(() => ui.reviewPayload('returned', 'x'.repeat(5001)), /5–5,000/);
});

test('legacy snapshots explicitly have no recorded actor, timestamp, or review', () => {
  const legacy = {origin:'legacy_snapshot', actor_user_id:null, actor_email:'', created_at:null, review_status:'not_recorded'};
  assert.equal(ui.reviewLabel(legacy), 'Not recorded (legacy snapshot)');
  assert.equal(ui.actorLabel(legacy), 'Actor not recorded (legacy snapshot)');
  assert.equal(ui.timeLabel(legacy), 'Time not recorded (legacy snapshot)');
});

test('analyst and reviewer provenance comes only from returned fields', () => {
  const item = {origin:'analyst', actor_user_id:'u-1', actor_email:'analyst@example.test',
    created_at:'2026-12-13T10:00:00Z', review_status:'approved',
    review:{reviewer_email:'reviewer@example.test', outcome:'approved', rationale:'Sources checked.', reviewed_at:'2026-12-13T11:00:00Z'}};
  assert.equal(ui.actorLabel(item), 'analyst@example.test');
  assert.equal(ui.timeLabel(item), item.created_at);
  assert.equal(ui.reviewLabel(item), 'Approved');
  assert.equal(item.review.reviewer_email, 'reviewer@example.test');
  assert.equal(item.review.reviewed_at, '2026-12-13T11:00:00Z');
  assert.equal(ui.reviewLabel({origin:'analyst', review_status:'pending'}), 'Awaiting reviewer sign-off');
  assert.equal(ui.reviewLabel({origin:'unknown', review_status:'future_state'}), 'Review status unavailable');
});

test('history preserves server order, accepts empty list, and rejects malformed payloads distinctly', () => {
  const items = [{id:'first'}, null, {id:'second'}];
  assert.deepEqual(JSON.parse(JSON.stringify(ui.listItems({items}))), [{id:'first'},{id:'second'}]);
  assert.deepEqual(JSON.parse(JSON.stringify(ui.listItems({items:[]}))), []);
  assert.equal(ui.listItems({}), null);
  assert.equal(ui.listItems(null), null);
});

test('authorization failures remain distinct and do not claim a mutation succeeded', () => {
  assert.match(ui.errorMessage({status:401}, 'Decision'), /session has ended/);
  assert.match(ui.errorMessage({status:403}, 'Decision'), /server denied this action/);
  assert.match(ui.errorMessage({status:404}, 'History'), /not available to the current account/);
  assert.equal(ui.errorMessage({message:'offline'}, 'History'), 'offline');
});

test('decision views avoid HTML injection and preserve authorization gates', () => {
  assert.match(source, /node\.textContent = String\(text\)/);
  assert.doesNotMatch(source, /\.innerHTML\s*=/);
  assert.match(source, /current\.id === payload\.current_decision_id/);
  assert.match(source, /item\.actor_user_id !== reviewer/);
  assert.match(source, /Legacy snapshots cannot receive reviewer sign-off/);
  assert.match(source, /Only the distinct reviewer currently designated on this case/);
});
