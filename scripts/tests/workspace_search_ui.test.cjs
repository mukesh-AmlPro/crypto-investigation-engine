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
