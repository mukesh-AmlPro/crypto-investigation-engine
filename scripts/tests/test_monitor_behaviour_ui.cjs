'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/monitoring.js'), 'utf8');
const ctx = {e: value => String(value).replaceAll('<', '&lt;'), txLink: (_, hash) => 'link:' + hash};
require('node:vm').runInNewContext(source.slice(source.indexOf('function behaviourExplanation'), source.indexOf('function alertRow')), ctx);

test('behaviour explanations show saved evidence, cite the alert and avoid fabricated transaction links', () => {
  for (const [alert_type, details, expected] of [
    ['velocity_spike', {baseline_days: 8, limit: 20, transfers: 24}, /8 active days/],
    ['dormant_reactivated', {idle_days: 99, minimum_idle_days: 90}, /minimum: 90 days/],
    ['correlated_alerts', {alert_types: ['one', '<two>', 'three']}, /one, &lt;two>, three/],
    ['possible_structuring', {threshold: '10', transfer_count: 25}, /Recorded count: 25/],
  ]) {
    const alert = {id: '<fixture>', alert_type, details, tx_hash: 'key'};
    const html = ctx.behaviourExplanation(alert);
    assert.match(html, expected);
    assert.match(html, /Alert &lt;fixture>.*does not establish intent/);
    assert.doesNotMatch(html, /<fixture>|<two>/);
    assert.equal(ctx.alertTransaction(alert), alert_type === 'dormant_reactivated' ? 'link:key' : '—');
  }
});

test('old records do not inherit current settings or made-up counts', () => {
  assert.match(ctx.behaviourExplanation({alert_type: 'dormant_reactivated'}), /minimum: unknown/);
  assert.match(ctx.behaviourExplanation({alert_type: 'possible_structuring'}), /count: unknown/);
  assert.equal(ctx.behaviourExplanation({alert_type: 'activity'}), '');
  assert.equal(ctx.alertTransaction({alert_type: 'activity', tx_hash: 'real'}), 'link:real');
});

test('near-threshold alerts identify units and disclose bounded evidence', () => {
  const explain = details => ctx.behaviourExplanation({alert_type: 'possible_structuring', id: 'id', details});
  const html = explain({asset: 'USDT', contract: '<token>', threshold: '10', transfer_count: 21,
    direction: 'in', transfers: Array.from({length: 20}, (_, i) => 'tx' + i)});
  assert.match(html, /Direction: incoming.*Recorded count: 21.*references in Details: 20/);
  assert.match(html, /Asset: USDT · Contract: &lt;token>/);
  assert.match(html, /first 20 transfer references/);
  const legacy = explain({threshold: '10', transfer_count: 25});
  assert.match(legacy, /Direction: unknown.*Asset grouping was not recorded.*may span different assets/);
  assert.match(legacy, /No transfer references were recorded/);
  assert.doesNotMatch(legacy, /are shown in Details|Review transaction IDs/);
  const partial = explain({direction: 'out', transfer_count: 4, transfers: ['tx', null, ' ', 'other']});
  assert.match(partial, /Direction: outgoing.*references in Details: 2/);
  assert.doesNotMatch(partial, /first 20/);
});

test('flow alerts state amounts, limits and the linked transaction', () => {
  const base = {id: 'f', tx_hash: 'tx1', details: {asset: '<b>', first_amount: '10', matched_amount: '9.5', share_pct: 95, minutes: 40, window_minutes: 60, counterparty: '<x>'}};
  const pass = ctx.behaviourExplanation({...base, alert_type: 'rapid_pass_through'});
  assert.match(pass, /Received 10 &lt;b>.*9\.5 \(95%\) within 40 minutes/);
  const loop = ctx.behaviourExplanation({...base, alert_type: 'circular_flow'});
  assert.match(loop, /to &lt;x>.*need a trace/);
  assert.equal(ctx.alertTransaction({...base, alert_type: 'circular_flow'}), 'link:tx1');
  const through = ctx.behaviourExplanation({...base, alert_type: 'circular_flow', details: {...base.details, through: ['<x>', '<y>'], middle_amount: '9.7', middle_tx: '<m>'}});
  assert.match(through, /to &lt;x>, which sent 9\.7 to &lt;y> \(&lt;m>\).*does not show that the same money came back/);
  assert.doesNotMatch(through, /<x>|<y>|<m>/);
  assert.equal(ctx.alertTransaction({alert_type: 'pending_transaction', tx_hash: 'pending:ab'}), 'link:ab');
  assert.equal(ctx.alertTransaction({alert_type: 'pending_transaction', tx_hash: 'pending-nonce:5'}), '—');
});

test('S6.13: bridge and entity alerts state the numbers they rest on', () => {
  const evil = '<img src=x>';
  const show = (alert_type, details) => { const html = ctx.behaviourExplanation({id: '1', alert_type, details}); assert.doesNotMatch(html, /<img|undefined|NaN/); return html; };
  assert.match(show('bridge_large_transfer', {amount: '9', asset: evil, direction: 'out', counterparty: evil, compared_with: 40, largest_before: '3', middle_before: '1', rule: 'Fixed limits.', note: evil}), /The largest of the 40 transfers before it in this direction was 3, the middle one 1/);
  assert.match(show('entity_holdings_fell', {asset: 'USDC', before: '10', now: '7', from_block: 5, to_block: 6, fell_percent: '30.0', addresses_compared: 2}), /10 at block 5, 7 at block 6 \(30\.0% less\), over 2 address/);
  assert.match(show('entity_addresses_changed', {added: [evil], removed: [], added_total: 1, removed_total: 0, addresses_now: 4}), /1 address\(es\) were added and 0 taken away; 4 are labelled now.*Removed: none/);
  assert.match(show('entity_large_transfer', {}), /An unknown amount of an unnamed token/);
  const page = require('node:fs').readFileSync(require('node:path').join(__dirname, '../../frontend/index.html'), 'utf8');
  for (const name of ['Bridge', 'Entity']) for (const part of ['Row', 'Note', '']) assert.match(page, new RegExp(`id="mrTarget${name}${part}"`));
});

test('a control change says when large outgoing transfers cannot be known (S6.14.07)', () => {
  const html = d => ctx.behaviourExplanation({id: 'a', alert_type: 'contract_control_changed', details: {change: 'Paused', nearby_changes: [], nearby_large_outgoing: [], ...d}, tx_hash: 'k'});
  assert.match(html({large_outgoing_known: false}), /large outgoing transfers unknown, because no large-transfer limit is set on this watch/);
  assert.match(html({large_outgoing_known: null}), /limit could not be read/);
  assert.match(html({large_outgoing_known: true, nearby_large_outgoing: [{}, {}]}), /2 large outgoing transfers already in your alerts/);
  assert.match(html({}), /0 large outgoing transfers already in your alerts/);  // older alerts keep their wording
});
