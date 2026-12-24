const {test} = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const ctx = vm.createContext({escapeHtml: s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`), fmtTime: v => v, table: (h, r) => r.map(x => x.join('|')).join('\n'), document: {addEventListener() {}}});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../frontend/stablecoins.js'), 'utf8'), ctx);
const {html} = ctx.stablecoinCheck, row = (p, s, more = {}) => ({symbol: 'USDT', network: 'ethereum', supply: '1000', price_check: {state: p, text: 'p'}, supply_check: {state: s, text: 's'}, ...more});

test('unknown values are never summed up as normal', () => {
  const out = html({rows: [row('normal', 'unknown', {supply: null})], summary: {serious: 0, watch: 0, unknown: 1, normal: 1}});
  assert.match(out, /some values are unknown/); assert.match(out, /\|unknown\|/); assert.ok(!/inside the expected range/.test(out));
  assert.match(html({rows: [row('odd', 'normal')], summary: {}}), /Unknown/);
});
test('findings are counted and everything from outside is escaped', () => {
  const out = html({rows: [row('serious', 'watch', {symbol: '<img>'})], summary: {serious: 1, watch: 1}, note: '<b>'});
  assert.match(out, /2 finding\(s\)/); assert.match(out, /message error/); assert.ok(!out.includes('<img>') && !out.includes('<b>'));
});
