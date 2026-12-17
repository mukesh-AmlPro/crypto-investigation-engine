'use strict';
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const src = readFileSync(join(__dirname, '../../frontend/overview.js'), 'utf8');
const start = src.indexOf('  function isCaseIdQuery');
const end = src.indexOf('  async function load()', start);
assert.ok(start >= 0 && end > start, 'overview command helpers exist');
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const empty = (text, href, cta) => '<div>' + esc(text) + (href ? '<a href="' + href + '">' + esc(cta) + '</a>' : '') + '</div>';
const helpers = new Function('esc', 'empty', 'ago', src.slice(start, end) + '; return {isCaseIdQuery,isDomainQuery,tasksForUser,myTaskRows};')(esc, empty, () => 'time');

test('case ID search only accepts the generated AML case identifier shape', () => {
  assert.equal(helpers.isCaseIdQuery('AML-20261213-A1B2C3D4'), true);
  assert.equal(helpers.isCaseIdQuery('aml-20261213-a1b2c3d4'), true);
  assert.equal(helpers.isCaseIdQuery('AML-20261213-A1B2C3'), false);
  assert.equal(helpers.isCaseIdQuery('AML-20261213-A1B2C3D4 trailing'), false);
});

test('domain search accepts domains and URLs but not IPs or wallet/transaction strings', () => {
  assert.equal(helpers.isDomainQuery('example.com'), true);
  assert.equal(helpers.isDomainQuery('https://sub.example.co.uk/path?q=1'), true);
  assert.equal(helpers.isDomainQuery('192.0.2.1'), false);
  assert.equal(helpers.isDomainQuery('0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045'), false);
  assert.equal(helpers.isDomainQuery('0x' + 'a'.repeat(64)), false);
  assert.equal(helpers.isDomainQuery('localhost'), false);
});

test('my tasks include only the current user assigned or review cases and exclude closed/unassigned rows', () => {
  const rows = helpers.tasksForUser([
    {id:'AML-1',assigned_to:'analyst@example.test',status:'open'},
    {id:'AML-2',reviewer_email:'ANALYST@example.test',status:'pending_review'},
    {id:'AML-3',assigned_to:'analyst@example.test',status:'closed'},
    {id:'AML-6',assigned_to:'analyst@example.test',status:'CLOSED'},
    {id:'AML-7',assigned_to:'analyst@example.test',status:' Closed '},
    {id:'AML-4',assigned_to:'other@example.test',status:'open'},
    {id:'AML-5',status:'open'}
  ], {email:'Analyst@example.test'});
  assert.deepEqual(rows.map(x => x.id), ['AML-1','AML-2']);
  assert.deepEqual(helpers.tasksForUser([{assigned_to:'analyst@example.test',status:'open'}], null), []);
});

test('my task rows escape case content and identify assignment/review status', () => {
  const html = helpers.myTaskRows([
    {id:'AML-1',title:'<img src=x onerror=alert(1)>',assigned_to:'analyst@example.test',status:'in_progress',priority:'high',updated_at:'2026-12-13'}
  ], {email:'analyst@example.test'});
  assert.ok(html.includes('&lt;img'));
  assert.ok(!html.includes('<img'));
  assert.match(html, /Assignee/);
  assert.match(html, /AML-1/);
});

test('overview routes case and domain queries through existing authenticated pages/APIs', () => {
  assert.ok(src.includes("api('/api/v1/cases/' + encodeURIComponent(query.toUpperCase()))"));
  assert.ok(src.includes('osForm.requestSubmit()'));
  assert.ok(src.includes('event.stopImmediatePropagation()'));
  assert.ok(src.includes("get('/api/v1/cases?limit=50')"));
  assert.ok(src.includes('No open cases assigned to you or awaiting your review'));
});
