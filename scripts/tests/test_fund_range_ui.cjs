const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const ctx = vm.createContext({esc, short: v => v, txLink: (n, h) => `[tx ${esc(h)}]`, addrLink: (n, a) => `[${esc(a)}]`});
vm.runInContext(read('fund-range.js'), ctx);
const {html} = ctx.fundRange, bad = '<img src=x>';
const row = {kind: 'arrived', address: 'X', at_least: '1', at_most: '5', rules: {fifo: '2', lifo: '5', pro_rata: '2.5'}, not_given_because: {}, mixed_in: [], mixed_in_count: 0, why: 'why', end: 'not_opened', labels: [], transactions: ['h1'], transaction_count: 3};
const asset = {asset: 'USDT', contract: 'C', traced: '10', transactions: 1, start_read_in_full: true, destinations: [row], passed: [], totals: {fifo: {given: '10', not_given: '0'}},
  left_out: {}, wallets_followed: 2, wallets_not_read_in_full: 0, limited_wallets: []};
const flow = (a = {}, r = {}) => html({available: true, note: 'note', assets_not_calculated: 0, assets: [{...asset, ...a, destinations: [{...row, ...r}]}]}, 'tron');

test('a destination shows a range and each rule, and never one answer', () => {
  const out = flow();
  assert.match(out, /<b>1 to 5 USDT<\/b>/); assert.match(out, /First in, first out<\/small><b>2</); assert.match(out, /Last in, first out<\/small><b>5</); assert.match(out, /pro rata\)<\/small><b>2\.5</);
  assert.match(out, /No figure is the true one/); assert.match(out, /\[tx h1\] and 2 more/); assert.match(out, /did not open this wallet/);
});
test('a rule that cannot be given is named with the wallet that stops it, not shown as zero', () => {
  const out = flow({totals: {fifo: {given: '4', not_given: '6'}}, wallets_not_read_in_full: 1, limited_wallets: [{address: 'W', reason: 'Older transfers were not read.'}], start_read_in_full: false},
    {rules: {fifo: null, lifo: '5', pro_rata: null}, not_given_because: {fifo: ['W'], pro_rata: ['tx:abc']}});
  assert.match(out, /First in, first out<\/small><b>Cannot be given/); assert.match(out, /Not read in full: \[W\]/); assert.match(out, /\[tx abc\]/);
  assert.match(out, /4 USDT could be placed and 6 could not/); assert.match(out, /may have sent more/); assert.match(out, /Older transfers were not read/);
});
test('services say that the calculation ends; the shared row, fees and left-out records are explained', () => {
  assert.match(flow({}, {end: 'service', labels: ['Exchange']}), /calculation ends here/);
  const out = flow({left_out: {unsettled: 2}, fees_not_taken_off: true}, {kind: 'rest', address: null, count: 12, transaction_count: undefined});
  assert.match(out, /All other places together \(12\)/); assert.match(out, /2 failed or not yet confirmed/); assert.match(out, /fees are not taken off/);
});
test('names from the chain are escaped, and empty cases say why', () => {
  const out = flow({asset: bad, contract: bad}, {address: bad, labels: [bad], why: bad, transactions: [bad], not_given_because: {fifo: [bad]}, mixed_in: [bad], mixed_in_count: 1});
  assert.ok(!out.includes('<img'));
  assert.match(html(undefined, 'x'), /Run the trace again/); assert.match(html({available: false, reason: 'Run a forward trace.'}, 'x'), /forward trace/);
  assert.match(html({available: true, assets: [{asset: 'A', message: 'Not calculated: x'}]}, 'x'), /Not calculated/);
});
test('the page loads it, shows it with the destinations and puts it into the JSON export', () => {
  assert.match(read('index.html'), /id="gRange"/); assert.match(read('index.html'), /src="fund-range\.js"/);
  assert.match(read('intel.js'), /fundRange\.show\(t\)/); assert.match(read('intel.js'), /fund_flow: G\.trace\?\.fund_flow/);
});
