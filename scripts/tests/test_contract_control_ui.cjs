// S6.14.06 and S5.10.04: issuer events on the contract card and the control-change alert text.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { runInNewContext } = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const intel = read('intel.js'), monitoring = read('monitoring.js'), html = read('index.html');
const pick = name => {
  const start = intel.indexOf('function ' + name + '(');
  assert.ok(start >= 0, name);
  return intel.slice(start, intel.indexOf('\n}\n', start) + 3);
};
const text = runInNewContext(pick('chainText') + pick('contractForensicsText') + '; contractForensicsText');

const out = text({is_contract: true, issuer_events: {token: 'USDC', state: 'incomplete', omitted: 4, note: 'Only blocks 1-2 were read.',
  events: [{event: 'Mint', block: 2, address: '0xabc\u202e', amount: '2.5', tx_hash: '0x1', timestamp: null}]}});
assert.match(out, /ISSUER CONTROL EVENTS \(USDC, newest first\): INCOMPLETE/);
assert.match(out, /time unknown · block 2 · Mint · 0xabc  · 2\.5 USDC · tx 0x1/);
assert.match(out, /4 more in this range are not listed/);
assert.match(out, /Only blocks 1-2 were read/);
assert.match(text({is_contract: true, issuer_events: {token: 'USDT', state: 'unavailable', events: [], note: 'unknown'}}), /UNAVAILABLE/);
assert.doesNotMatch(text({is_contract: true}), /ISSUER CONTROL/);

assert.match(html, /<input type="checkbox" id="mrTargetControl"> Contract owner/);
assert.match(monitoring, /contract_control: controlShown && \$\('mrTargetControl'\)\.checked/);
assert.match(monitoring, /\$\('mrTargetControlNote'\)\.textContent/);
assert.match(monitoring, /This is timing, not proof of cause/);
console.log('contract control UI checks passed');
