'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const {runInNewContext} = require('node:vm');

test('wallet investigation makes trace optional and renders weighted evidence with limits', () => {
  const js = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  assert.match(js, /trace_hops=\$\{traceHops\}/);
  assert.match(js, /Calculate indirect exposure \(2-hop trace\)/);
  assert.match(js, /renderTraceExposure/);
  assert.match(js, /Partial coverage can omit paths/);
  assert.match(js, /Trace sources:/);
  assert.match(js, /txLink\(network, hash\)/);
});


test('sample value display separates terminal amount from seed denominator and handles missing data', () => {
  const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  const match = source.match(/function formatTraceSampleValue\\(v\\) \\{[\\s\\S]*?\\n\\}/);
  assert.ok(match, 'sample formatter exists');
  const format = runInNewContext(match[0] + '; formatTraceSampleValue');
  assert.equal(format({amount: '8', asset: 'BTC', seed_outgoing_sample: '10', value_weight_pct: 80}),
    '8 BTC terminal-transfer sample / 10 BTC seed outgoing sample · 80% per-asset sample weight');
  assert.equal(format({amount: '8', asset: 'BTC', seed_outgoing_sample: null, value_weight_pct: null}),
    '8 BTC terminal-transfer sample / seed outgoing sample unavailable · unweighted');
});
