'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = f => fs.readFileSync(path.join(__dirname, '../../frontend', f), 'utf8');

test('operator line never invents details', () => {
  const ctx = {document: {readyState: 'loading', addEventListener() {}}, fetch: () => Promise.reject(new Error('x'))};
  vm.runInNewContext(read('sitefooter.js'), ctx);
  assert.equal(ctx.siteFooterUx.operatorLine({}), '');  // nothing invented and no placeholder text
  assert.equal(ctx.siteFooterUx.operatorLine({operator_name: 'A Ltd', operator_address: 'Jaipur', contact_email: 'a@b.in'}), 'A Ltd · Jaipur · a@b.in');
});

test('legal page covers the required sections', () => {
  const html = read('legal.html');
  for (const id of ['privacy', 'rights', 'cookies', 'terms', 'refunds', 'disclaimer', 'grievance', 'contact']) assert.match(html, new RegExp(`id="${id}"`));
  assert.match(html, /Digital Personal Data Protection Act, 2023/);
  assert.match(html, /Data Protection Board of India/);
  assert.doesNotMatch(html, /18 or older/);  // owner decision 2026-12-12: no age line
  assert.match(html, /free of charge/);
  assert.doesNotMatch(html, /there is no public sign-up/);
});

test('data-collecting forms ask for consent', () => {
  assert.match(read('index.html'), /id="suTerms" required/);
  assert.match(read('signup.js'), /accept_terms:/);
  assert.match(read('report.html'), /id="rConsent" required/);
  assert.match(read('report.js'), /consent: \$\('rConsent'\)\.checked/);
  for (const f of ['home.html', 'products.html', 'report.html', 'legal.html', 'index.html']) assert.match(read(f), /sitefooter\.js/, f);
});

test('no third-party scripts, embeds or tracking on public pages', () => {
  for (const f of ['home.html', 'products.html', 'report.html', 'legal.html', 'index.html', '404.html', 'share.html']) {
    assert.doesNotMatch(read(f), /<(script|iframe|img|link)[^>]+(src|href)="https?:\/\//i, f);
    assert.doesNotMatch(read(f), /google-analytics|googletagmanager|facebook\.net|hotjar|clarity\.ms/i, f);
  }
});

test('homepage has one resources collection and an eight-module tour', () => {
  const html = read('home.html');
  assert.equal((html.match(/id="resources"/g) || []).length, 1);
  const resources = html.slice(html.indexOf('<section id="resources"'), html.indexOf('<section id="docs"'));
  assert.equal((resources.match(/class="card"/g) || []).length, 4);
  for (const heading of ['Investigation guides', 'Scam and phishing awareness', 'Official sources', 'How to read results']) {
    assert.equal((resources.match(new RegExp('<h3>' + heading.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '</h3>', 'g')) || []).length, 1, heading);
  }
  assert.doesNotMatch(resources, /aria-hidden="true" inert/);

  const modules = ['trace', 'explorer', 'defi', 'monitor', 'risk', 'cases', 'assistant', 'utilities'];
  const tabModules = [...html.matchAll(/<button class="ttab"[^>]*data-module="([^"]+)"/g)].map(match => match[1]);
  const sceneModules = [...html.matchAll(/<div class="scene [^"]+" data-module="([^"]+)"/g)].map(match => match[1]);
  assert.deepEqual(tabModules, modules);
  assert.deepEqual(sceneModules, modules);
  assert.match(html, /Illustrative demo data · not live/);
  assert.match(html, /@media\(max-width:1000px\)\{\.resources-grid/);
  assert.match(html, /@media\(max-width:620px\)\{\.resources-grid/);
});


test('tour links tabs to panels and stops scheduling frames during keyboard use and reduced motion', () => {
  const field = () => ({
    classList:{toggle() {}, add() {}, remove() {}},
    style:{setProperty(k, v) { this[k] = v; }, getPropertyValue(k) { return this[k]; }},
    setAttribute(k, v) { this[k] = v; }, addEventListener(k, fn) { this[k] = fn; },
    focus() { this.focused = true; }
  });
  const tabs = Array.from({length:8}, field), scenes = Array.from({length:8}, field);
  const root = field(), pause = field(), motion = field(), document = field();
  root.querySelectorAll = selector => selector === '.ttab' ? tabs : scenes;
  document.getElementById = id => id === 'tour' ? root : pause;
  const matchMedia = query => query.includes('reduced-motion') ? motion : {matches:false};
  const frames = new Set();
  let next = 0;
  vm.runInNewContext(read('tour.js'), {
    document, window:{matchMedia}, matchMedia, performance:{now:() => 0},
    requestAnimationFrame() { frames.add(++next); return next; },
    cancelAnimationFrame(id) { frames.delete(id); }
  });
  assert.equal(frames.size, 1);
  root.focusin({target:tabs[0]});
  assert.equal(frames.size, 0);
  root.keydown({target:tabs[0], key:'End', preventDefault() {}});
  assert.equal(tabs[7].focused, true);
  assert.equal(tabs[7]['aria-controls'], scenes[7].id);
  assert.equal(scenes[7]['aria-labelledby'], tabs[7].id);
  assert.equal(scenes[7].role, 'tabpanel');
  assert.deepEqual(tabs.filter(t => t.tabIndex === 0), [tabs[7]]);
  root.keydown({target:pause, key:'Home', preventDefault() { assert.fail('caught non-tab key'); }});
  root.focusout({relatedTarget:null});
  assert.equal(frames.size, 1);
  motion.matches = true;
  motion.change();
  assert.equal(frames.size, 0);
  assert.equal(pause.hidden, true);
  motion.matches = false;
  motion.change();
  pause.click();
  assert.equal(frames.size, 0);
  pause.click();
  assert.equal(frames.size, 1);
  document.hidden = true;
  document.visibilitychange();
  assert.equal(frames.size, 0);
});
