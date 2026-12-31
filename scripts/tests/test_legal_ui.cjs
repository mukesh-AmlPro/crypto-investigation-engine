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

test('public research pages resolve and are linked from public and report surfaces', () => {
  const pages = ['methodology.html', 'data-sources.html', 'limitations.html'];
  for (const page of pages) {
    assert.ok(fs.existsSync(path.join(__dirname, '../../frontend', page)), page);
    const html = read(page);
    assert.match(html, /<main\b/i, page);
    assert.match(html, /<a class="skip" href="#main">/, page);
    assert.match(html, /<meta name="viewport"/i, page);
    assert.match(html, /methodology\.css/, page);
    assert.match(html, /<nav\b[\s\S]*aria-label=/i, page);
    assert.match(html, /<script src="\/dashboard\/sitefooter\.js"/, page);
  }
  const css = read('methodology.css');
  assert.match(css, /:focus-visible/, 'keyboard focus indicator');
  assert.match(css, /@media\(max-width:\d+px\)/, 'small-screen layout');
  const main = fs.readFileSync(path.join(__dirname, '../../backend/app/main.py'), 'utf8');
  assert.match(main, /app\.mount\(["']\/dashboard["'], static_pages\.PageFiles\(directory=str\(FRONTEND_DIR\), html=True\)/);
  const footer = read('sitefooter.js');
  for (const page of pages) assert.ok(footer.includes('/dashboard/' + page), page);
  assert.match(read('casereport.js'), /\/dashboard\/methodology\.html#how-to-read/);
  const methodology = read('methodology.html');
  assert.match(methodology, /id="how-to-read"/, 'report help anchor target');
  for (const label of ['Verified blockchain facts', 'Source-reported intelligence', 'Heuristic indicators', 'Analyst hypotheses and conclusions']) {
    assert.ok(methodology.includes(label), label);
  }
  assert.match(methodology, /proof of wrongdoing/i);
  assert.match(read('limitations.html'), /do not establish common control/i);
  assert.match(read('data-sources.html'), /last successful sync/i);
});

test('the public footer keeps its own links and only gains the operator line', () => {
  const added = [], box = {children: [], style: {}, appendChild: n => added.push(n), prepend: (...n) => added.unshift(...n)};
  const footer = {querySelector: q => q === '.fgrid' ? {} : null, appendChild() {}};
  const document = {readyState: 'complete', querySelectorAll: () => [footer], createTextNode: textContent => ({textContent}), createElement: () => box};
  vm.runInNewContext(read('sitefooter.js'), {document, fetch: () => new Promise(() => {}), localStorage: {getItem: () => '1'}});
  assert.equal(added.length, 0);
  const part = read('partials/footer.html');
  for (const link of ['/legal#privacy', '/legal#terms', '/legal#cookies', '/legal#grievance', '/legal#contact', '/dashboard/limitations.html', '/verify-report', '/correction']) assert.ok(part.includes(`href="${link}"`), link);
});

test('no third-party scripts, embeds or tracking on public pages', () => {
  for (const f of ['home.html', 'products.html', 'solutions.html', 'about.html', 'trust.html', 'coverage.html', 'help.html', 'report.html', 'legal.html', 'index.html', '404.html', 'share.html',
    'methodology.html', 'data-sources.html', 'limitations.html']) {
    assert.doesNotMatch(read(f), /<(script|iframe|img|link)[^>]+(src|href)="https?:\/\//i, f);
    assert.doesNotMatch(read(f), /google-analytics|googletagmanager|facebook\.net|hotjar|clarity\.ms/i, f);
  }
});

test('research links remain usable before operator details arrive or if unavailable', async () => {
  for (const info of [null, {operator_name:'Synthetic operator'}]) {
    const children = [];
    const footer = {querySelector: () => null, appendChild(node) { this.box = node; }};
    const document = {
      readyState:'complete', querySelectorAll: () => [footer],
      createTextNode: textContent => ({textContent}),
      createElement: tag => ({tag, style:{}, appendChild: node => children.push(node),
        prepend: (...nodes) => children.unshift(...nodes)})
    };
    let finish;
    const fetch = () => new Promise(resolve => { finish = resolve; });
    vm.runInNewContext(read('sitefooter.js'), {document, fetch, localStorage:{getItem:() => '1'}});
    const links = () => children.filter(node => node.href).map(node => node.href);
    const initial = links();
    assert.deepEqual(initial.slice(0, 3), ['/dashboard/methodology.html', '/dashboard/data-sources.html', '/dashboard/limitations.html']);
    finish({ok:true, json: async () => info});
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(links(), initial);
    assert.equal(children[0].textContent, info ? info.operator_name : 'Methodology');
  }
});

test('focus under the cookie notice moves the page up by the covered part (Firefox, WCAG 2.4.11)', () => {
  const listeners = {}, scrolled = [];
  const el = () => ({style: {}, children: [], setAttribute() {}, append(...n) { this.children.push(...n); }, appendChild(n) { this.children.push(n); }, addEventListener() {}});
  const bar = Object.assign(el(), {offsetHeight: 60, isConnected: true, contains: n => n === bar || bar.children.includes(n), getBoundingClientRect: () => ({top: 700, bottom: 760, left: 16, right: 344})});
  let made = 0;
  const document = {readyState: 'complete', querySelectorAll: () => [], getElementById: () => null, createTextNode: textContent => ({textContent}),
    createElement: () => (made++ === 0 ? bar : el()), documentElement: {style: {}}, body: Object.assign(el(), {style: {}}),
    addEventListener: (type, fn) => { listeners[type] = fn; }};
  vm.runInNewContext(read('sitefooter.js'), {document, window: {scrollBy: o => scrolled.push(o)}, fetch: () => new Promise(() => {}), localStorage: {getItem: () => null}});
  assert.equal(document.documentElement.style.scrollPaddingBottom, '88px', 'room for the notice under the page');
  const focus = rect => listeners.focusin({target: {getBoundingClientRect: () => ({left: 20, right: 340, ...rect})}});
  focus({top: 600, bottom: 690});    // above the notice: nothing moves
  focus({top: 650, bottom: 740});    // 40 px under the notice
  assert.deepEqual(scrolled.map(o => o.top), [52]);
  listeners.focusin({target: bar.children[1]});   // the OK button of the notice itself
  bar.isConnected = false;           // notice closed
  focus({top: 650, bottom: 740});
  assert.equal(scrolled.length, 1);
});

test('a select keeps a visible focus outline in the light theme, because WebKit paints no box-shadow on it', () => {
  const css = read('light.css');
  assert.match(css, /body\.light \.field:focus\{[^}]*outline:none/);
  assert.match(css, /body\.light select\.field:focus-visible\{outline:2px solid #c2410c/);
});
