'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const ctx = {document: {addEventListener() {}}, escapeHtml: s => String(s).replace(/</g, '&lt;').replace(/"/g, '&quot;'),
  api: async () => ({network: 'ethereum', address: '0x<a>', note: 'n', official_sanctions: [],
    attributed_labels: [{label: 'L', category: 'exchange', classification: 'INDEPENDENTLY VERIFIED', confidence: 'high', source: 'S', exportable: false}],
    unverified_intelligence: [{categories: ['sanctioned'], entity: null, dataset: 'MBAL', sanctions_note: 'x'}], research_observations: [],
    same_address_on_other_evm_networks: {}})};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/central.js'), 'utf8'), ctx);

test('master search keeps layers apart and marks non-exportable and non-official items', async () => {
  const html = await ctx.centralUx.RENDER.search('ethereum', '0xabc');
  assert.match(html, /0x&lt;a>/);
  assert.match(html, /Official sanctions matches<\/b> \(0\)/);
  assert.match(html, /not exportable/);
  assert.match(html, /not an official sanctions match/);
});
