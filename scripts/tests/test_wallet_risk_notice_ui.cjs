'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const ctx = {};
vm.runInNewContext(source.slice(source.indexOf('function walletRiskNotice('), source.indexOf('function renderWallet(p)')), ctx);

test('wallet risk panel warns when other factors can still produce a score', () => {
  assert.match(ctx.walletRiskNotice({classification: 'Insufficient data', dataset_available: true}), /other evidence/);
  assert.match(ctx.walletRiskNotice({dataset_available: false}), /coverage is incomplete/);
  assert.match(ctx.walletRiskNotice({classification: 'Confirmed sanctions address match', dataset_stale: true}), /OFAC SDN snapshot is outdated/);
  assert.equal(ctx.walletRiskNotice({classification: 'No match found', dataset_available: true, dataset_stale: false}), '');
});
