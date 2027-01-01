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
  const match = source.match(/function formatTraceSampleValue\(v\) \{[\s\S]*?\n\}/);
  assert.ok(match, 'sample formatter exists');
  const format = runInNewContext(match[0] + '; formatTraceSampleValue');
  assert.equal(format({amount: '8', asset: 'BTC', seed_outgoing_sample: '10', value_weight_pct: 80}),
    '8 BTC terminal-transfer sample / 10 BTC seed outgoing sample · 80% per-asset sample weight');
  assert.equal(format({amount: '8', asset: 'BTC', seed_outgoing_sample: null, value_weight_pct: null}),
    '8 BTC terminal-transfer sample / seed outgoing sample unavailable · unweighted');
});


test('the trace links include the ordered witness, terminal sample and denominator without losing NFT zero', () => {
  const source = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
  const format = source.match(/function formatTraceSampleValue\(v\) \{[\s\S]*?\n\}/)[0];
  const links = source.match(/function traceSampleLinks\(network, finding\) \{[\s\S]*?\n\}/)[0];
  const render = runInNewContext(format + '\n' + links + ';traceSampleLinks', {
    esc: value => String(value).replaceAll('<','&lt;'), addrLink: (_, a) => 'addr:' + a, txLink: (_, t) => 'tx:' + t
  });
  const html = render('ethereum', {path: ['start', 'middle', 'end'], value_by_asset: [
    {asset: 'ART', amount: '2', contract: 'CaseSensitive', token_id: 0, seed_outgoing_sample: '4',
      value_weight_pct: 50, path_tx_hashes: ['first','last'], tx_hashes: ['last'], seed_tx_hashes: ['first','extra']},
    {asset: '<other>', amount: '8', unweighted_reason: 'Shared service <unsupported>'}
  ]});
  assert.match(html, /addr:start.*addr:middle.*addr:end/);
  assert.match(html, /ART \(CaseSensitive\) #0/);
  assert.match(html, /Supporting path: tx:first.*tx:last/);
  assert.match(html, /Terminal sample: tx:last/);
  assert.match(html, /Seed outflows: tx:first, tx:extra/);
  assert.match(html, /unweighted.*Shared service &lt;unsupported>/);
  assert.doesNotMatch(html, /<other>|<unsupported>/);
});
