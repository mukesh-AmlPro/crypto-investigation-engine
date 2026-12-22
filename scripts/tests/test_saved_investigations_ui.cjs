const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const overview = source.slice(source.indexOf('async function loadOverview()'), source.indexOf('// Networks whose transaction identifiers'));

test('overview displays the saved investigation total independently of the returned page', async () => {
  const elements = {};
  const responses = {
    '/api/v1/chains': { networks: [], count: 0 },
    '/api/v1/intel/sanctions/status': {},
    '/api/v1/workspace/watchlist': { items: [] },
    '/api/v1/workspace/investigations': { total: 201, items: Array(200).fill({}) },
  };
  const context = { api: async url => responses[url], $: id => elements[id] ??= {} };
  vm.runInNewContext(overview, context);
  await context.loadOverview();
  assert.equal(elements.statInv.textContent, 201);
  responses['/api/v1/workspace/investigations'] = { total: 0, items: [] };
  await context.loadOverview();
  assert.equal(elements.statInv.textContent, 0);
});
