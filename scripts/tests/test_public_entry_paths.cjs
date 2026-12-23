'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const home = fs.readFileSync(path.join(root, 'frontend/home.html'), 'utf8');
const dashboard = fs.readFileSync(path.join(root, 'frontend/index.html'), 'utf8');

test('landing explains coverage and connects search to sign-in guidance and network feedback', () => {
  const hero = home.match(/<section id="home"[\s\S]*?<\/section>/)[0];
  assert.match(hero, /<a href="#networks">Check coverage by network<\/a>/);
  assert.match(home, /id="networks"/);
  assert.match(hero, /<input [^>]*id="q"[^>]*aria-describedby="searchHint omniPills"/);
  assert.match(hero, /id="searchHint">[^<]*Sign in/);
  assert.match(hero, /id="omniPills"[^>]*aria-live="polite"/);
});

test('landing search has a focus ring and a separate submit row on phones', () => {
  const css = fs.readFileSync(path.join(root, 'frontend/hero3d.css'), 'utf8');
  assert.match(home, /href="\/dashboard\/hero3d.css"/);
  assert.match(css, /\.h3copy \.omni:focus-within\{outline:2px solid/);
  const phone = css.match(/@media\(max-width:540px\)\{([\s\S]*?)\n\}/)[1];
  assert.match(phone, /\.omni\{display:grid;grid-template-columns:auto minmax\(0,1fr\)/);
  assert.match(phone, /\.omni \.btn\{grid-column:1\/-1;min-height:44px/);
});

test('public header lists the eight tools, then the information sections in order', () => {
  const nav = home.match(/<nav class="main" id="mainNav" aria-label="Main">([\s\S]*?)<\/nav>/);
  assert.ok(nav, 'main navigation exists');
  const links = [...nav[1].matchAll(/<a href="([^"]+)">([^<]+)<\/a>/g)]
    .map(match => ({href:match[1], label:match[2]}));
  assert.match(nav[1], /<details class="mega" id="mega"><summary>Platform<\/summary>/);
  assert.deepEqual([...nav[1].matchAll(/href="\/products\/([a-z]+)"/g)].map(m => m[1]), ['trace', 'explorer', 'defi', 'monitor', 'risk', 'cases', 'ai', 'osint']);
  assert.deepEqual(links, [
    {href:'#solutions', label:'Solutions'},
    {href:'#intelligence', label:'Intelligence'},
    {href:'#networks', label:'Coverage'},
    {href:'#resources', label:'Resources'}
  ]);
});

test('hero exposes exactly the three supported task entry paths after the search', () => {
  const searchAt = home.indexOf('<form id="searchForm"');
  const pathsAt = home.indexOf('<nav class="entry-paths', searchAt);
  const pathsEnd = home.indexOf('</nav>', pathsAt);
  assert.ok(searchAt >= 0 && pathsAt > searchAt && pathsEnd > pathsAt, 'entry paths follow the search form');
  const markup = home.slice(pathsAt, pathsEnd + 6);
  const links = [...markup.matchAll(/<a class="entry-path" href="([^"]+)"><b>([^<]+)<\/b>/g)]
    .map(match => ({href:match[1], label:match[2]}));
  assert.deepEqual(links, [
    {href:'/dashboard/#wallet', label:'Investigate'},
    {href:'/dashboard/#screen', label:'Screen'},
    {href:'/dashboard/#cases', label:'Build a case'}
  ]);
  for (const path of ['wallet', 'screen', 'cases']) {
    assert.ok(dashboard.includes('data-page="' + path + '"'), 'dashboard page exists: ' + path);
  }
  assert.match(home, /Choose how to start/);
  assert.match(home, /Sign in to run the full investigation/);
});

test('entry paths remain visible and usable on narrow screens', () => {
  assert.match(home, /\.entry-paths\{display:grid;grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
  assert.match(home, /@media\(max-width:700px\)\{\.entry-paths\{grid-template-columns:1fr\}/);
  assert.match(home, /\.entry-path:hover,\.entry-path:focus-visible/);
});

test('public search survives sign-in and submits once without putting the query in the URL', () => {
  const vm = require('node:vm');
  const read = file => fs.readFileSync(path.join(root, 'frontend', file), 'utf8');
  const submit = read('home.js').match(/\$\('searchForm'\)\.addEventListener\('submit',[\s\S]*?\n  \}\);/)[0];
  const consume = read('intel.js').match(/let pending = null;[^\n]+\n  if \(pending\)[^\n]+/)[0];
  const saved = new Map();
  const searches = [];
  let handler;
  const fields = {
    searchForm: {addEventListener: (_, fn) => { handler = fn; }},
    q: {value: '   '},
    quickInput: {},
    quickForm: {requestSubmit: () => searches.push(fields.quickInput.value)}
  };
  const context = {
    $: id => fields[id], location: {},
    sessionStorage: {
      setItem: (key, value) => saved.set(key, value),
      getItem: key => saved.get(key) ?? null,
      removeItem: key => saved.delete(key)
    }
  };
  vm.runInNewContext(submit, context);
  handler({preventDefault() {}});
  assert.equal(saved.size, 0);
  assert.equal(context.location.href, undefined);
  fields.q.value = '  synthetic-wallet  ';
  handler({preventDefault() {}});
  assert.equal(context.location.href, '/dashboard/#overview');
  vm.runInNewContext('{' + consume + '}', context);
  assert.equal(context.location.hash, '#overview');
  assert.equal(saved.size, 0);
  context.location.hash = '#cases';
  vm.runInNewContext('{' + consume + '}', context);
  assert.deepEqual(searches, ['synthetic-wallet']);
  assert.equal(context.location.hash, '#cases');
});
