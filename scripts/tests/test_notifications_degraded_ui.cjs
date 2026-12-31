'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/notifications.js'), 'utf8');
const start = source.indexOf('function notificationBadgeState');
const end = source.indexOf('function showToast', start);
assert.notEqual(start, -1);
assert.notEqual(end, -1);
const escapeHtml = value => String(value).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const item = value => '<a>' + escapeHtml(value.title) + '</a>';
const helpers = new Function('item', 'escapeHtml', source.slice(start, end) +
  '\nreturn {notificationBadgeState, notificationListContent};')(item, escapeHtml);
const {notificationListContent, notificationBadgeState} = helpers;

test('successful empty result says caught up only when every requested feed loaded', () => {
  const html = notificationListContent([], [], {alerts:false, signups:false});
  assert.match(html, /You are all caught up/);
  assert.doesNotMatch(html, /could not be loaded/);
});

test('alert-feed failure is explicit and never shown as an empty all-clear', () => {
  const html = notificationListContent([], [], {alerts:true, signups:false});
  assert.match(html, /Open alert notifications could not be loaded/);
  assert.match(html, /list may be incomplete/);
  assert.doesNotMatch(html, /You are all caught up/);
});

test('partial alerts remain visible when admin sign-up feed fails', () => {
  const html = notificationListContent([{title:'Open alert'}], ['<div class="notif-sum">1 open alert</div>'], {alerts:false, signups:true});
  assert.match(html, /Open alert/);
  assert.match(html, /Pending sign-up requests could not be loaded/);
});

test('failure notices are announced separately from interactive list contents', () => {
  const html = notificationListContent([], [], {alerts:true, signups:true});
  assert.match(html, /role="status"/);
  assert.match(html, /Open alert notifications could not be loaded/);
  assert.match(html, /Pending sign-up requests could not be loaded/);
  assert.ok(source.includes("unavailable.alerts = true"));
  assert.ok(source.includes("unavailable.signups = true"));
  assert.ok(!source.includes("byId('notifList').setAttribute"));
});

test('failed zero-count feeds keep an unavailable badge and bell panel action reachable', () => {
  const badge = notificationBadgeState(0, {alerts:true, signups:false});
  assert.deepEqual(badge, {
    text:'?', hidden:false,
    label:'Notifications: one or more sources are unavailable; results may be incomplete'
  });
  assert.ok(source.includes("byId('notifBell').addEventListener('click', e => { e.stopPropagation(); toggle(!open); }"));
  assert.ok(source.includes("c.classList.toggle('hidden', badge.hidden)"));
  const html = notificationListContent([], [], {alerts:true, signups:true});
  assert.match(html, /role="status"/);
  assert.match(html, /Open alert notifications could not be loaded/);
  assert.match(html, /Pending sign-up requests could not be loaded/);
});

test('live status notices are separate from interactive notification links', () => {
  const html = notificationListContent([{title:'Open alert'}], [], {alerts:false, signups:true});
  assert.ok(html.indexOf('<a>Open alert</a>') < html.indexOf('<div class="notif-sum" role="status">'));
  assert.match(html, /<div class="notif-sum" role="status">/);
});

test('a support-notice failure is named and never shown as all caught up (S11.9.02)', () => {
  const html = notificationListContent([], [], {alerts: false, signups: false, corrections: false, support: true});
  assert.match(html, /Support answers could not be loaded/);
  assert.doesNotMatch(html, /You are all caught up/);
  assert.equal(notificationBadgeState(0, {support: true}).text, '?');
  assert.ok(source.includes("api('/api/v1/support/notices')") && source.includes("href: '#accountSecurity'") && source.includes("href: '#control'"));
});
