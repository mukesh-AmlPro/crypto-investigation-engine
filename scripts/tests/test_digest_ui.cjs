'use strict';
// S6.19.03: daily digest preference and summary in the monitoring page.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/monitoring.js'), 'utf8');
const html = readFileSync(join(__dirname, '../../frontend/index.html'), 'utf8');
const start = src.indexOf('  function digestHtml(');
const end = src.indexOf('  async function loadPrefs()');
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const digestHtml = new Function('escapeHtml', src.slice(start, end) + '; return digestHtml;')(escapeHtml);

test('digest summary shows counts, failing checks and the caveat, escaped', () => {
  const out = digestHtml({period_hours: 24, new_alerts: 3, new_by_severity: {critical: 1, high: 2}, watches: 4, open_alerts: 5,
    failing_watches: [{}], note: 'Quiet <day>'});
  assert.match(out, /3 new alert\(s\) \(critical 1, high 2, medium 0, low 0\) on 4 watched wallet\(s\); 5 open\. 1 watch check\(s\) failing\./);
  assert.match(out, /Quiet &lt;day&gt;/);
  assert.equal(digestHtml(null), '');
});

test('the digest preference is a real checkbox that is loaded and saved', () => {
  assert.match(html, /<input type="checkbox" id="npDigest"> Email me a daily digest<\/label>/);
  assert.match(src, /digest_enabled: !!\(\$\('npDigest'\) && \$\('npDigest'\)\.checked\)/);
  assert.match(src, /\$\('npDigest'\)\.checked = !!p\.digest_enabled/);
});

test('an open coverage-gap alert offers reading the missed transfers (S6.19.02)', () => {
  assert.match(src, /a\.alert_type === 'coverage_gap' && a\.status !== 'resolved' && a\.watch_id \? `<button class="btn secondary" type="button" data-reconcile="\$\{e\(a\.watch_id\)\}">Read missed transfers<\/button>`/);
  assert.match(src, /api\(`\/api\/v1\/monitoring\/watches\/\$\{encodeURIComponent\(button\.dataset\.reconcile\)\}\/reconcile`, \{method: 'POST'\}\)/);
  assert.match(src, /const reconcileBtn = ev\.target\.closest\('\[data-reconcile\]'\);\n      if \(reconcileBtn\) return reconcileWatch\(reconcileBtn\);/);
});

test('designation notices for earlier-assessed addresses are listed with a review action (S6.10)', () => {
  const s2 = src.slice(src.indexOf('  function noticesHtml('), src.indexOf('  async function loadNotices()'));
  const noticesHtml = new Function('e', s2 + '; return noticesHtml;')(escapeHtml);
  assert.equal(noticesHtml([]), '');
  const out = noticesHtml([{id: 'n1', network: 'bitcoin', address: '<a>', entity_name: 'X', last_assessed_at: 't'}]);
  assert.match(out, /Newly sanctioned addresses your organisation assessed earlier \(1\)/);
  assert.match(out, /&lt;a&gt;/);
  assert.match(out, /data-dn-ack="n1">Reviewed<\/button>/);
  assert.match(html, /<div id="dnNotices" aria-live="polite"><\/div>/);
});

test('alert delivery verification is summarised per channel (S6.18)', () => {
  const s4 = src.slice(src.indexOf('  function deliverySummary('), src.indexOf('  async function alertAction('));
  const deliverySummary = new Function(s4 + '; return deliverySummary;')();
  assert.match(deliverySummary({deliveries: []}), /No channel delivery for this alert/);
  assert.equal(deliverySummary({deliveries: [{channel: 'Slack', delivered_at: 't', attempts: 2},
    {channel: 'Hook', next_retry_at: 'r', attempts: 1}, {channel: 'TG', status: 'error: HTTP 404', attempts: 1}]}),
    'Slack: delivered after 2 attempt(s) · Hook: failed, retry at r after 1 attempt(s) · TG: failed (error: HTTP 404) after 1 attempt(s)');
  assert.match(src, /data-act="deliveries">Delivery<\/button>/);
});

test('watch rules offer the extra on-chain targets only where available (S6.13)', () => {
  assert.match(html, /<input type="checkbox" id="mrTargetFreeze"> Stablecoin issuer freezes this address/);
  assert.match(html, /<input type="checkbox" id="mrTargetApprovals"> New unlimited or high-risk token approvals \(EVM\)/);
  assert.match(src, /\$\('mrTargetFreezeRow'\)\.style\.display = t\.targets\.stablecoin_freeze\.available \? '' : 'none'/);
  assert.match(src, /stablecoin_freeze: freezeShown && \$\('mrTargetFreeze'\)\.checked, approvals: approvalsShown && \$\('mrTargetApprovals'\)\.checked/);
});
