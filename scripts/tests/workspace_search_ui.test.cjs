const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('search results are grouped, escaped and link cases', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/workspace-search.js'), 'utf8'), ctx);
  const html = ctx.workspaceSearchUi.resultsHtml({note: 'n', results: {cases: [{id: 'C1', title: '<x>', status: 'open'}], notes: []}});
  assert.match(html, /Cases \(1\)/);
  assert.match(html, /data-open-case="C1">&lt;x&gt;/);
  assert.doesNotMatch(html, /Case notes/);
  assert.match(ctx.workspaceSearchUi.resultsHtml({results: {}}), /Nothing found/);
});

test('case board groups by status and offers moves within the four columns', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/workspace-search.js'), 'utf8'), ctx);
  const html = ctx.workspaceSearchUi.kanbanHtml([{id: 'A', title: 'a', status: 'open'}, {id: 'Z', title: '<z>', status: 'closed'}]);
  assert.match(html, /data-move="A" data-to="in_progress"/);
  assert.doesNotMatch(html, /data-move="A" data-to="closed"/);
  assert.match(html, /data-move="Z" data-to="pending_review"/);
  assert.match(html, /&lt;z&gt;/);
});

test('home summary shows counts and highlights overdue tasks', () => {
  const ctx = {};
  ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/workspace-search.js'), 'utf8'), ctx);
  const html = ctx.workspaceSearchUi.homeHtml({cases_by_status: {open: 2}, open_alerts_by_severity: {high: 1}, my_open_tasks: 3, my_overdue_tasks: 1});
  assert.match(html, /2 open, 0 in progress/);
  assert.match(html, /open alerts: 1 high/);
  assert.match(html, /<b>1 overdue<\/b>/);
});
