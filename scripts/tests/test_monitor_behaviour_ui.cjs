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
  const html = explain({asset: 'USDT', contract: '<token>', threshold: '10', transfer_count: 21});
  assert.match(html, /Asset: USDT · Contract: &lt;token>/);
  assert.match(html, /first 20 transfer references/);
  assert.match(explain({threshold: '10'}), /Asset grouping was not recorded/);
});
