// The transaction risk panel: every finding with its source, every check, and no "Low" wording when nothing was found.
const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const src = fs.readFileSync(path.join(__dirname, '../../frontend/intel.js'), 'utf8');
const part = src.slice(src.indexOf('function txRiskClass'), src.indexOf('function sancClass'));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const ctx = vm.createContext({esc, badgeClass: b => 'badge b-' + b.split(' ')[0], addrLink: (n, a) => esc(a), table: (h, r) => r.map(x => x.join('|')).join('\n')});
vm.runInContext(part + ';globalThis.api = {txRiskClass, txRiskHtml}', ctx);
const {txRiskClass, txRiskHtml} = ctx.api;

test('no finding is neutral, other bands keep their colour', () => {
  assert.equal(txRiskClass({band: 'Low'}), 'badge');
  assert.equal(txRiskClass({band: 'High'}), 'badge b-High');
  assert.equal(txRiskClass({band: 'Insufficient data'}), 'badge b-Insufficient');
});
test('findings, checks and limits are shown and escaped; only https sources become links', () => {
  const html = txRiskHtml('ethereum', {explanation: 'x', not_checked: 'Not checked here', disclaimer: 'd', checks: [{name: 'Sanctions lists', result: 'Incomplete'}],
    findings: [{text: '<img>', address: null, source: 'A', source_url: 'https://a.test/'}, {text: 't', address: '0x1', source: 'B', source_url: 'javascript:alert(1)'}]});
  assert.ok(!html.includes('<img>') && !html.includes('javascript:'));
  assert.match(html, /href="https:/); assert.match(html, /Sanctions lists<\/small><b>Incomplete/); assert.match(html, /Not checked here/);
});
test('an older response without the new fields still renders', () => assert.match(txRiskHtml('bitcoin', {explanation: 'old'}), /old/));
