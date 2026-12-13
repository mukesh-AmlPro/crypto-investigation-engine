'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const home = fs.readFileSync(path.join(root, 'frontend/home.html'), 'utf8');
const dashboard = fs.readFileSync(path.join(root, 'frontend/index.html'), 'utf8');

test('public header keeps the four primary information sections in order', () => {
  const nav = home.match(/<nav class="main" id="mainNav" aria-label="Main">([\s\S]*?)<\/nav>/);
  assert.ok(nav, 'main navigation exists');
  const links = [...nav[1].matchAll(/<a href="([^"]+)">([^<]+)<\/a>/g)]
    .map(match => ({href:match[1], label:match[2]}));
  assert.deepEqual(links, [
    {href:'#platform', label:'Platform'},
    {href:'#solutions', label:'Solutions'},
    {href:'#networks', label:'Networks'},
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
