'use strict';
// S12.20.07: exercise the shipped sidebar and hash handler without a server.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../frontend', file), 'utf8');
const html = read('index.html');

function element(route) {
  const classes = new Set();
  return {
    dataset: {page: route},
    getAttribute: key => key === 'href' ? '#' + route : null,
    classList: {toggle(name, on) { if (on) classes.add(name); else classes.delete(name); }},
    active: () => classes.has('active')
  };
}

test('each investigator sidebar link selects only its own page and title, including on return', () => {
  const pages = Array.from(html.matchAll(/<section class="page(?: active)?" data-page="([^"]+)"/g), m => element(m[1]));
  const links = Array.from(html.matchAll(/<nav class="nav"[^>]*>([\s\S]*?)<\/nav>/g))
    .flatMap(m => Array.from(m[1].matchAll(/<a\b[^>]*href="#([^"]+)"[^>]*>/g))
      .filter(a => !/admin-only/.test(a[0])).map(a => element(a[1])));
  const title = {};
  const location = {};
  const handlers = {};
  const ctx = {
    location, setTimeout() {}, // Disable the background trace template load.
    window: {addEventListener(type, fn) { handlers[type] = fn; }, scrollTo() {}},
    document: {
      addEventListener() {},
      querySelector: selector => pages.find(p => selector === '.page[data-page="' + p.dataset.page + '"]'),
      querySelectorAll: selector => ({'.page': pages, '.nav a': links})[selector] || []
    },
    $: id => id === 'pageTitle' ? title : {addEventListener() {}}
  };
  vm.runInNewContext(read('intel.js'), ctx);
  ctx.loadWatchlist = ctx.loadOverview = async () => {};
  const active = nodes => nodes.filter(n => n.active()).map(n => n.dataset.page);
  function check(route, expectedTitle) {
    handlers.hashchange();
    assert.deepEqual(active(pages), [route]);
    assert.deepEqual(active(links), [route]);
    assert.equal(title.textContent, expectedTitle);
  }
  const tools = {
    flow: 'Fund flow canvas', wallet: 'Wallet intelligence', safe: 'Safe multisig monitor',
    watchlist: 'Watchlist', screen: 'Address screening', cases: 'Cases',
    assistant: 'Investigation assistant', osint: 'OSINT: public sources'
  };
  for (const [route, label] of Object.entries(tools)) {
    const link = links.find(a => a.dataset.page === route);
    assert.ok(link, 'Missing investigator link for ' + route);
    location.hash = link.getAttribute('href');
    check(route, label);
  }
  location.hash = '#unknown-tool';
  check('overview', 'Crypto Investigator');
  location.hash = '#flow';
  check('flow', tools.flow);
});
