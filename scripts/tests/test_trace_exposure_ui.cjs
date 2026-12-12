'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

test('wallet investigation makes trace optional and renders weighted evidence with limits', () => {
  const js = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  assert.match(js, /trace_hops=\$\{traceHops\}/);
  assert.match(js, /Calculate indirect exposure \(2-hop trace\)/);
  assert.match(js, /renderTraceExposure/);
  assert.match(js, /Partial coverage can omit paths/);
  assert.match(js, /Trace sources:/);
  assert.match(js, /txLink\(network, hash\)/);
});
