'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../frontend/monitoring.js'), 'utf8');

async function render(alerts, options = {}) {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {
      value: '', innerHTML: '', classList: {add() {}},
      addEventListener(type, callback) { this[type] = callback; }
    });
    return nodes.get(id);
  };
  let onPage;
  vm.runInNewContext(script, {
    $: node, escapeHtml: value => String(value ?? '').replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch])),
    fmtTime: String, addrLink: (network, address) => String(address), txLink: String,
    table: (headers, rows) => rows.map(row => row.join('|')).join('\n'),
    URLSearchParams, location: {hash: '#watchlist'},
    signedInUser: {email: 'analyst@example.test'}, openCase() {},
    notify() {},
    api: options.api || (async url => url.includes('/alerts?') ? {items: alerts} : {}),
    document: {addEventListener(_, callback) { callback(); }},
    window: {confirm: options.confirm, addEventListener(_, callback) { onPage = callback; }}, setInterval() {}
  });
  onPage();
  await new Promise(resolve => setImmediate(resolve));
  node('alBulkAction').value = options.action;
  return node('alTable');
}

test('current-page grouping retains every individual alert and action', async () => {
  const alerts = [
    {id:'a1', watch_id:'watch-1', alert_type:'large_transaction', severity:'medium', title:'First', status:'open', created_at:'2026-12-01T10:00:00Z'},
    {id:'a2', watch_id:'watch-1', alert_type:'large_transaction', severity:'critical', title:'Second', status:'open', created_at:'2026-12-01T11:00:00Z'},
    {id:'a3', watch_id:'watch-2', alert_type:'sanctions_match', severity:'high', title:'Third', status:'open', created_at:'2026-12-01T12:00:00Z'}
  ];
  const tableNode = await render(alerts);
  tableNode.click({target:{closest: selector => selector === '[data-group-alerts]' ? {} : null}});
  const html = tableNode.innerHTML;
  assert.match(html, /<strong>2 alerts<\/strong> · watch watch-1 · rule large_transaction/);
  assert.match(html, /<strong>1 alert<\/strong> · watch watch-2 · rule sanctions_match/);
  for (const id of ['a1','a2','a3']) {
    assert.match(html, new RegExp('data-al="' + id + '" data-act="acknowledged"'));
    assert.match(html, new RegExp('data-al="' + id + '" data-act="comments"'));
    assert.match(html, new RegExp('data-al="' + id + '" data-act="case"'));
  }
  assert.match(html, /Grouping covers only this loaded page/);
  assert.match(html, /no additional priority score is calculated/);
});

test('groups sort by server severity and then newest available timestamp', async () => {
  const tableNode = await render([
    {id:'older', watch_id:'a', alert_type:'rule', severity:'medium', title:'Older', status:'open', created_at:'2026-12-01T10:00:00Z'},
    {id:'critical', watch_id:'z', alert_type:'rule', severity:'critical', title:'Critical', status:'open', created_at:'2026-12-01T08:00:00Z'},
    {id:'newer', watch_id:'b', alert_type:'rule', severity:'medium', title:'Newer', status:'open', created_at:'2026-12-01T11:00:00Z'}
  ]);
  tableNode.click({target:{closest: selector => selector === '[data-group-alerts]' ? {} : null}});
  const html = tableNode.innerHTML;
  assert.ok(html.indexOf('watch z') < html.indexOf('watch b'));
  assert.ok(html.indexOf('watch b') < html.indexOf('watch a'));
});

test('missing group keys stay isolated and supplied labels are escaped', async () => {
  const tableNode = await render([
    {id:'m1', alert_type:'rule', severity:'low', title:'One', status:'open'},
    {id:'m2', alert_type:'rule', severity:'low', title:'Two', status:'open'},
    {id:'x', watch_id:'<img>', alert_type:'<script>', severity:'high', title:'Three', status:'open'}
  ]);
  tableNode.click({target:{closest: selector => selector === '[data-group-alerts]' ? {} : null}});
  const html = tableNode.innerHTML;
  assert.match(html, /<strong>1 alert<\/strong> · watch unavailable:m1 · rule rule/);
  assert.match(html, /<strong>1 alert<\/strong> · watch unavailable:m2 · rule rule/);
  assert.match(html, /&lt;img&gt;/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<img>|<script>/);
});

test('confirmation evidence is clearly labelled as observed depth and never protocol finality', async () => {
  const tableNode = await render([
    {id:'observed', watch_id:'watch-1', alert_type:'large_transaction', severity:'high', title:'Observed transfer', status:'open',
      details:{confirmation:{status:'observed', confirmations:12, inclusion_block:100, latest_block:111, note:'Observed confirmation depth only.'}}},
    {id:'unchecked', watch_id:'watch-2', alert_type:'large_transaction', severity:'low', title:'Unverified transfer', status:'open',
      details:{confirmation:{status:'not_checked', confirmations:null, note:'<script>do not inject</script>'}}}
  ]);
  const html = tableNode.innerHTML;
  assert.match(html, /Observed confirmation depth · 12 confirmations · inclusion block 100 · observed head 111/);
  assert.match(html, /Observed depth does not establish protocol finality/);
  assert.match(html, /Not checked/);
  assert.match(html, /&lt;script&gt;do not inject&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>do not inject/);
});

test('bulk actions require confirmation and submit only checked page versions', async () => {
  const items = ['one', 'two'].map(id => ({id, updated_at:'v1', title:id, severity:'low', status:'open'}));
  const posts = [];
  let approved = false;
  const table = await render(items, {
    action:'assign:analyst@example.test',
    confirm(message) {
      assert.match(message, /analyst@example.test for 1 selected/);
      return approved;
    },
    async api(url, request) {
      if (url.includes('/alerts?')) return {items};
      if (url.endsWith('/alerts/bulk')) {
        posts.push(JSON.parse(request.body));
        return {batch_size:1};
      }
      return {};
    }
  });
  assert.match(table.innerHTML, /data-bulk-id="two"/);
  table.querySelectorAll = () => [{dataset:{bulkId:'two'}}, {dataset:{bulkId:'off-page'}}];
  const button = {};
  const event = {target:{closest: selector => selector === '[data-apply-bulk]' ? button : null}};
  await table.click(event);
  assert.equal(posts.length, 0);
  approved = true;
  await table.click(event);
  assert.deepEqual(posts, [{alerts:[{id:'two', updated_at:'v1'}], changes:{assigned_to:'analyst@example.test'}}]);
  assert.equal(button.disabled, false);
});

test('bulk disposition survives an assignee outage and refresh restores assignment', async () => {
  const items = ['one', 'two'].map(id => ({id, updated_at:'v1', title:id, severity:'low', status:'open'}));
  let lookups = 0;
  const posts = [];
  const table = await render(items, {
    action:'resolved',
    confirm: message => message.includes('resolved for 2 selected'),
    async api(url, request) {
      if (url.endsWith('/assignees')) {
        if (++lookups === 1) throw new Error('Unavailable');
        return {items:[{email:'analyst@example.test'}]};
      }
      if (url.includes('/alerts?')) return {items};
      if (url.endsWith('/alerts/bulk')) {
        posts.push(JSON.parse(request.body));
        return {batch_size:2};
      }
      return {};
    }
  });
  assert.doesNotMatch(table.innerHTML, /value="assign:/);
  table.querySelectorAll = () => items.map(({id}) => ({dataset:{bulkId:id}}));
  await table.click({target:{closest: selector => selector === '[data-apply-bulk]' ? {} : null}});
  assert.deepEqual(posts, [{
    alerts:items.map(({id, updated_at}) => ({id, updated_at})), changes:{status:'resolved'}
  }]);
  assert.equal(lookups, 2);
  assert.match(table.innerHTML, /value="assign:analyst@example.test"/);
});
