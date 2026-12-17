'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('frontend/label-disputes.js', 'utf8');
const sandbox = {URL, console};
sandbox.globalThis = sandbox;
vm.runInNewContext(source, sandbox, {filename:'frontend/label-disputes.js'});
const ui = sandbox.labelDisputeUi;

test('uses the authenticated label dispute and review API routes', () => {
  assert.equal(ui.disputeUrl('label/id ?'), '/api/v1/labels/records/label%2Fid%20%3F/disputes');
  assert.equal(ui.disputesUrl(), '/api/v1/labels/disputes?limit=100');
  assert.equal(ui.disputeEventsUrl('d/1'), '/api/v1/labels/disputes/d%2F1/events');
  assert.equal(ui.reviewUrl('d/1'), '/api/v1/labels/disputes/d%2F1/review');
  assert.equal(ui.appealUrl('d/1'), '/api/v1/labels/disputes/d%2F1/appeals');
  assert.equal(ui.appealReviewUrl('d/1'), '/api/v1/labels/disputes/d%2F1/appeals/review');
});

test('accepts supported report types and trims rationale within backend limits', () => {
  const payload = ui.buildDisputePayload('incorrect_attribution', '  Specific documented concern.  ', '');
  assert.deepEqual(JSON.parse(JSON.stringify(payload)), {
    report_type:'incorrect_attribution', rationale:'Specific documented concern.', evidence_url:''
  });
  assert.throws(() => ui.buildDisputePayload('unsupported', 'A sufficiently long rationale.', ''), /report type/);
  assert.throws(() => ui.buildDisputePayload('other', 'short', ''), /10 and 4,000/);
  assert.throws(() => ui.buildDisputePayload('other', 'x'.repeat(4001), ''), /10 and 4,000/);
});

test('evidence references must be credential-free HTTP(S) URLs of at most 500 chars', () => {
  assert.equal(ui.buildDisputePayload('other', 'A sufficiently long rationale.', 'https://example.org/evidence').evidence_url,
    'https://example.org/evidence');
  for (const url of ['javascript:alert(1)', 'ftp://example.org/file', 'https://user:pass@example.org/x', 'not a url']) {
    assert.throws(() => ui.buildDisputePayload('other', 'A sufficiently long rationale.', url), /HTTP\(S\)/);
  }
  assert.throws(() => ui.buildDisputePayload('other', 'A sufficiently long rationale.', 'https://example.org/' + 'x'.repeat(500)), /500 characters/);
});

test('admin decisions require a supported decision and a 10 to 2,000 character rationale', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(ui.buildReviewPayload('dismiss', ' Reviewed against the cited source. '))),
    {decision:'dismiss', rationale:'Reviewed against the cited source.'});
  assert.throws(() => ui.buildReviewPayload('edit_label', 'A sufficiently long rationale.'), /review decision/);
  assert.throws(() => ui.buildReviewPayload('start_review', 'too short'), /10 and 2,000/);
  assert.throws(() => ui.buildReviewPayload('start_review', 'x'.repeat(2001)), /10 and 2,000/);
});

test('appeal submission and review payloads enforce supported decisions and bounded provenance URLs', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(ui.buildAppealPayload('  A corrected primary source was published.  ', 'https://example.org/source'))),
    {rationale:'A corrected primary source was published.', evidence_url:'https://example.org/source'});
  assert.throws(() => ui.buildAppealPayload('short', ''), /10 and 4,000/);
  for (const url of ['javascript:alert(1)', 'https://user:pass@example.org/x', 'ftp://example.org/x']) {
    assert.throws(() => ui.buildAppealPayload('A sufficiently specific appeal rationale.', url), /HTTP\(S\)/);
  }
  assert.deepEqual(JSON.parse(JSON.stringify(ui.buildAppealReviewPayload('reopen_review', 'Request another evidence-based review.'))),
    {decision:'reopen_review', rationale:'Request another evidence-based review.'});
  assert.throws(() => ui.buildAppealReviewPayload('change_label', 'A sufficiently long appeal review rationale.'), /appeal decision/);
  assert.throws(() => ui.buildAppealReviewPayload('dismiss', 'short'), /10 and 2,000/);
});

test('distinguishes a valid empty server response from malformed visibility data', () => {
  assert.deepEqual(ui.visibleDisputes({items:[]}), []);
  assert.equal(ui.visibleDisputes({}), null);
  assert.equal(ui.visibleDisputes({items:[{id:'a'}, null, 'bad', {id:'b'}]}).length, 2);
});

test('review controls are shown only for server-returned open statuses', () => {
  assert.equal(ui.reviewable({status:'new'}), true);
  assert.equal(ui.reviewable({status:'IN_REVIEW'}), true);
  assert.equal(ui.reviewable({status:'dismissed'}), false);
  assert.equal(ui.reviewable({status:'correction_required'}), false);
});

test('appeal controls are limited to closed report decisions', () => {
  assert.equal(ui.appealable({status:'dismissed'}), true);
  assert.equal(ui.appealable({status:'correction_required'}), true);
  assert.equal(ui.appealable({status:'new'}), false);
  assert.equal(ui.appealable({status:'in_review'}), false);
  assert.equal(ui.appealable(null), false);
});

test('UI renders untrusted server text as text and discloses no mutation/notification capability', () => {
  assert.match(source, /node\.textContent = String\(text/);
  assert.doesNotMatch(source, /\.innerHTML\s*=/);
  assert.match(source, /does not change the current label, sanctions result, or risk output/);
  assert.match(source, /This UI does not change the label or recalculate risk/);
  assert.match(source, /existing manual label review process/);
  assert.match(source, /Appeal actions record human review only; labels and risk output are unchanged/);
  assert.doesNotMatch(source, /notification sent|rescore complete|label corrected automatically/i);
});

test('wallet form waits for authenticated profile data and watches label rendering', () => {
  assert.match(source, /W\.profile/);
  assert.match(source, /typeof MutationObserver === 'function'/);
  assert.match(source, /new MutationObserver\(addWalletForm\)/);
  assert.match(source, /typeof signedInUser !== 'undefined' && signedInUser\?\.role === 'super_admin'/);
});

test('only the latest refresh can update the report list or unlock its button', async () => {
  const refresh = {}, status = {setAttribute() {}};
  const list = {replaceChildren() { this.row = null; }, append(row) { this.row = row; }};
  const board = {querySelector(selector) {
    return selector.includes('refresh') ? refresh : selector.includes('status') ? status : list;
  }};
  const requests = [];
  const context = {board, api: () => new Promise((resolve, reject) => requests.push({resolve, reject}))};
  vm.runInNewContext(source.replace('let board;', 'let board = globalThis.board;'), context);
  context.document = {createElement: () => ({})};
  const load = context.labelDisputeUi.refreshDisputes;
  const stale = load(), failed = load(), current = load();
  requests[1].reject(new Error('old failure'));
  await failed;
  assert.equal(refresh.disabled, true);
  assert.equal(status.className, 'message');
  requests[2].resolve({items:[]});
  await current;
  const row = list.row;
  assert.match(row.textContent, /No correction reports/);
  assert.equal(refresh.disabled, false);
  requests[0].resolve({items:[]});
  await stale;
  assert.equal(list.row, row);
});

test('a failed review restores only decisions enabled before submission', async () => {
  const context = {api: async () => { throw new Error('Save failed'); }};
  vm.runInNewContext(source.replace('globalThis.labelDisputeUi = {', 'globalThis.labelDisputeUi = {reviewControls,'), context);
  const controls = [];
  let click;
  context.document = {createElement(tag) {
    const node = {
      dataset:{}, style:{}, setAttribute() {}, append() {},
      addEventListener(name, fn) { if (name === 'click') click = fn; },
      querySelectorAll(selector) { return controls.filter(x => selector === 'button' || !x.disabled); }
    };
    if (tag === 'button') controls.push(node);
    if (tag === 'textarea') node.value = 'Synthetic review rationale';
    return node;
  }};
  context.labelDisputeUi.reviewControls({id:'sample', status:'in_review'}, () => {});
  click({target:{closest:() => controls[1]}, preventDefault() {}});
  assert.ok(controls.every(x => x.disabled));
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(controls.map(x => x.disabled), [true, false, false]);
});
