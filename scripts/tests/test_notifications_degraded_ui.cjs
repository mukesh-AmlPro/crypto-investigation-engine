'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/notifications.js'), 'utf8');
const start = source.indexOf('function notificationListContent');
const end = source.indexOf('function showToast', start);
assert.notEqual(start, -1);
assert.notEqual(end, -1);
const escapeHtml = value => String(value).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const item = value => '<a>' + escapeHtml(value.title) + '</a>';
const helpers = new Function('item', 'escapeHtml',
  source.slice(source.indexOf('function notificationBadgeState'), end) +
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

test('failure notices are text-escaped and the live region announces updates', () => {
  const html = notificationListContent([], [], {alerts:true, signups:true});
  assert.match(html, /Open alert notifications could not be loaded/);
  assert.match(html, /Pending sign-up requests could not be loaded/);
  assert.match(source, /byId\('notifList'\)\.setAttribute\('role', 'status'\)/);
  assert.match(source, /byId\('notifList'\)\.setAttribute\('aria-live', 'polite'\)/);
  assert.match(source, /unavailable\.alerts = true/);
  assert.match(source, /unavailable\.signups = true/);
  assert.doesNotMatch(html, /<script/i);
});

test('failed zero-count feeds keep an unavailable badge and bell panel action reachable', () => {
  const badge = notificationBadgeState(0, {alerts:true, signups:false});
  assert.deepEqual(badge, {
    text:'?', hidden:false,
    label:'Notifications: one or more sources are unavailable; results may be incomplete'
  });
  assert.match(source, /byId\\('notifBell'\\)\\.addEventListener\\('click',[^]*toggle\\(!open\\)/);
  assert.match(source, /c\\.classList\\.toggle\\('hidden', badge\\.hidden\\)/);
  const html = notificationListContent([], [], {alerts:true, signups:true});
  assert.match(html, /role="status"/);
  assert.match(html, /Open alert notifications could not be loaded/);
  assert.match(html, /Pending sign-up requests could not be loaded/);
});

test('live status notices are separate from interactive notification links', () => {
  const html = notificationListContent([{title:'Open alert'}], [], {alerts:false, signups:true});
  assert.match(html, /<a>Open alert<\\/a>/);
  assert.match(html, /<div class="notif-sum" role="status">/);
  assert.doesNotMatch(html, /<div[^>]*role="status"[^>]*>[\\s\\S]*<a>/);
});
