'use strict';
// The type of a contract on the wallet, transaction and graph pages (S13.12): escaped, with its source, and never as an owner.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');
const cut = (text, start, end) => text.slice(text.indexOf(start), text.indexOf(end, text.indexOf(start)));
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = {escapeHtml, esc: escapeHtml, short: a => a.slice(0, 8)};
vm.runInNewContext(cut(read('app.js'), 'function codeBadge', 'function short(') + cut(read('intel.js'), 'function contractTypeHtml', "document.addEventListener('click', async ev => {\n  const b = ev.target.closest && ev.target.closest('[data-codecheck]')") +
  cut(read('intel.js'), 'function addrLink', '\n') + '\nglobalThis.out = {codeBadge, contractTypeHtml};', ctx);

test('a badge names the type, its source and shared money', () => {
  const html = ctx.out.codeBadge({title: 'Trading pool', meaning: 'Has <b>', shared_funds: 'a trading pool', sweeps: false, source: 'AWS "x"', as_of: '2027-01-01'});
  assert.match(html, />Trading pool<\/span>$/);
  assert.match(html, /Has &lt;b&gt; The money of many people is pooled here \(a trading pool\)\. Read from the code\. Source: AWS &quot;x&quot;, as of 2027-01-01\./);
  assert.match(ctx.out.codeBadge({title: 'Deposit contract', sweeps: true}), /passed on to a fixed parent wallet/);
  assert.equal(ctx.out.codeBadge(null) + ctx.out.codeBadge(undefined) + ctx.out.codeBadge({}), '');
});

test('the wallet page shows what a clone runs and offers the live check', () => {
  const t = {network: 'ethereum', address: '0x1', title: 'NFT contract', kind: 'clone', meaning: 'Minimal proxy.', runs: '0xabcdef0123', runs_meaning: 'NFT functions.', same_program: 21815355, basis: 'Verified technical classification',
    source: {name: 'AWS', url: 'https://registry.opendata.aws/', licence: 'MIT No Attribution'}, as_of: '2027-01-01', limits: 'It does not name an owner.'};
  const html = ctx.out.contractTypeHtml(t);
  for (const part of ['Contract type: NFT contract', 'data-investigate="0xabcdef0123"', '2,18,15,355 addresses run exactly this program', 'It does not name an owner.', 'data-codecheck="0x1"', 'as of 2027-01-01']) assert.ok(html.includes(part), part);
  assert.match(ctx.out.contractTypeHtml({...t, runs: null, same_program: null}), /No common program/);
  assert.equal(ctx.out.contractTypeHtml(null), '');
});

test('the canvas keeps the type with every wallet', () => {
  const flow = read('flow.js');
  assert.equal((flow.match(/n\.code = |m\.code = |code: info\.code|code: q\.code/g) || []).length, 5);
  assert.match(flow, /n\.code \? `\$\{n\.code\.title\} · \$\{netName\(n\.net\)\}` : netName\(n\.net\)/);
});
