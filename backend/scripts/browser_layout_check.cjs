'use strict';
// S12.20.06: layout regression check without stored screenshots. The main signed-in pages, with data, at 360, 768 and 1440 px in the
// dark and light themes. It fails on sideways page overflow, text or buttons cut off, controls over one another or under 24 by 24 px,
// text below WCAG AA contrast, text still saying it is loading, and page errors.
// Runs against browser_fixture_server.py (invented chain data, no provider). Text over a picture is not measured; over a gradient
// it is measured against the least readable stop.
const playwright = require('playwright');
// S12.20: AMLPRO_BROWSER_ENGINE=firefox or webkit runs the same check in Gecko or WebKit (the engine of Safari, not Safari itself).
const ENGINE = process.env.AMLPRO_BROWSER_ENGINE || 'chromium';
if (!['chromium', 'firefox', 'webkit'].includes(ENGINE)) throw new Error('AMLPRO_BROWSER_ENGINE must be chromium, firefox or webkit');
const assert = require('node:assert/strict');
const base = process.env.AMLPRO_LOOKUP_URL || 'http://localhost:8766';
const WALLET = '1FixtureWa11etxxxxxxxxxxxxxxxxxxxx', TX = 'b2'.repeat(32);
const PAGES = ['overview', 'wallet', 'transaction', 'utilities', 'history', 'flow', 'graph', 'crosschain', 'screen', 'watchlist', 'cases', 'safe',
  'osint', 'scam', 'assistant', 'customers', 'analytics', 'investigations', 'playbooks', 'labels', 'networks', 'sanctions', 'data', 'accountSecurity'];

// Runs in the page. Returns [kind, element, detail] for everything wrong on what is shown now.
function inspect() {
  const found = [], width = document.documentElement.clientWidth;
  const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : '') +
    ' "' + (el.getAttribute('aria-label') || el.textContent || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 40) + '"';
  const shown = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 1 && r.height > 1 && s.visibility === 'visible' && el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});
  };
  // The part of an element that its scrolling or clipping ancestors leave visible.
  const clip = (el, rect = el.getBoundingClientRect()) => {
    let {left, top, right, bottom} = rect;
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const r = p.getBoundingClientRect();
      left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom);
    }
    return {left, top, right, bottom};
  };
  const scrolls = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowX)) return true; return false; };
  const roots = [document.querySelector('.page.active'), document.querySelector('header.top')].filter(Boolean);
  const all = roots.flatMap(r => [...r.querySelectorAll('*')]).filter(el => !el.closest('svg') && shown(el));

  if (document.documentElement.scrollWidth > innerWidth + 1) {
    const wide = all.filter(el => el.getBoundingClientRect().right > width + 1 && !scrolls(el)).pop();
    found.push(['sideways overflow', wide ? name(wide) : 'page', document.documentElement.scrollWidth + ' px in ' + innerWidth]);
  }
  for (const el of all) {
    const s = getComputedStyle(el), r = el.getBoundingClientRect(), own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    // Cut off: a button or a piece of text wider than its own box, or past the edge of the screen with no way to scroll to it.
    const button = el.matches('button, .btn, summary');
    if ((button || own) && !el.matches('input, textarea, select, option') && s.textOverflow !== 'ellipsis' &&
        ((el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0 && (button || s.overflowX === 'hidden')) ||
         (el.scrollHeight > el.clientHeight + 4 && el.clientHeight > 0 && s.overflowY === 'hidden'))) found.push(['cut off', name(el), '']);
    else if ((button || own) && !scrolls(el) && (r.right > width + 1 || r.left < -1) && r.right > 0 && r.left < width) found.push(['off screen', name(el), Math.round(r.right) + ' px']);
    // Typography (S12.18.03): nothing under 11 px, and only the interface font or a fixed-width one.
    if (own && parseFloat(s.fontSize) < 11) found.push(['text under 11 px', name(el), s.fontSize]);
    if (own && !/^"?(Inter|JetBrains Mono|Space Grotesk|ui-monospace|monospace)/.test(s.fontFamily)) found.push(['other font', name(el), s.fontFamily.split(',')[0]]);
    if (own && /^(Loading|Retrieving|Checking)\b/.test(el.textContent.trim())) found.push(['still loading', name(el), '']);
  }

  const controls = all.filter(el => el.matches('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab]'));
  for (const el of controls) {
    // A link inside a sentence is exempt (WCAG 2.5.8); a checkbox or radio button is pressed through its label too.
    const inline = el.tagName !== 'INPUT' && getComputedStyle(el).display === 'inline' && [...el.parentElement.childNodes].some(n => n !== el && n.nodeType === 3 && n.textContent.trim().length > 1);
    if (inline) continue;
    const target = el.matches('input[type=checkbox], input[type=radio]') && el.closest('label') || el, r = target.getBoundingClientRect();
    if (r.width < 23.5 || r.height < 23.5) found.push(['under 24 px', name(el), Math.round(r.width) + ' x ' + Math.round(r.height)]);
  }
  // Line by line: a link that wraps to a second line does not cover the text between its two parts.
  const boxes = controls.flatMap(el => [...el.getClientRects()].map(r => [el, clip(el, r)])).filter(([, b]) => b.right - b.left > 2 && b.bottom - b.top > 2);
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const [a, x] = boxes[i], [b, y] = boxes[j];
    if (a.contains(b) || b.contains(a)) continue;
    // A button set inside a field, such as Show on a password, is meant to be there while the field keeps room for it.
    const [field, inset] = a.tagName === 'INPUT' ? [a, b] : [b, a], f = field.getBoundingClientRect(), t = inset.getBoundingClientRect();
    if (field.tagName === 'INPUT' && inset.matches('button') && t.right <= f.right && t.left >= f.right - parseFloat(getComputedStyle(field).paddingRight) - 1) continue;
    const w = Math.min(x.right, y.right) - Math.max(x.left, y.left), h = Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top);
    if (w > 2 && h > 2) found.push(['overlap', name(a) + ' and ' + name(b), Math.round(w) + ' x ' + Math.round(h)]);
  }

  const rgba = c => { const m = c.match(/[\d.]+/g); if (!m) return [0, 0, 0, 0]; const v = m.map(Number);
    return c.startsWith('color(srgb') ? [v[0] * 255, v[1] * 255, v[2] * 255, v[3] ?? 1] : [v[0], v[1], v[2], v[3] ?? 1]; };
  const over = (top, under) => [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  // Every colour that can be behind an element: flat colours, and each stop of a gradient. null behind a picture.
  const backgrounds = el => {
    const layers = [];
    for (let p = el; p; p = p.parentElement) {
      const s = getComputedStyle(p), c = rgba(s.backgroundColor);
      if (s.backgroundImage.includes('url(')) return null;
      const stops = (s.backgroundImage.match(/(rgba?|color)\([^()]*\)/g) || []).map(rgba);
      if (stops.length) layers.push(stops);
      if (c[3] > 0) layers.push([c]);
      if (c[3] === 1 || (stops.length && stops.every(x => x[3] === 1))) break;
    }
    const base = document.body.classList.contains('light') ? [255, 255, 255, 1] : [0, 0, 0, 1];
    return layers.reverse().reduce((under, layer) => [...new Map(under.flatMap(u => layer.map(top => over(top, u))).map(c => [c.map(Math.round).join(), c])).values()].slice(0, 24), [base]);
  };
  const light = c => { const [r, g, b] = c.slice(0, 3).map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  for (const el of all) {
    if (el.matches('option, :disabled') || el.closest(':disabled') || ![...el.childNodes].some(n => n.nodeType === 3 && /[\p{L}\p{N}]/u.test(n.textContent))) continue;
    const behind = backgrounds(el);
    if (!behind) continue;
    const s = getComputedStyle(el), color = rgba(s.color);
    for (let p = el; p; p = p.parentElement) color[3] *= Number(getComputedStyle(p).opacity);
    const [ratio, under] = behind.map(u => { const [hi, lo] = [light(over(color, u)), light(u)].sort((a, b) => b - a); return [(hi + 0.05) / (lo + 0.05), u]; }).sort((a, b) => a[0] - b[0])[0];
    const size = parseFloat(s.fontSize), large = size >= 24 || (size >= 18.66 && Number(s.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5) - 0.02) found.push(['low contrast', name(el), ratio.toFixed(2) + ':1 ' + s.color + ' on ' + under.slice(0, 3).map(Math.round)]);
  }
  return found;
}

// A page is measured once its requests have been quiet for a moment, so that what they bring is on the screen.
async function settle(page, open) {
  const end = Date.now() + 8000;
  for (let quiet = 0; quiet < 3 && Date.now() < end; quiet = open.size ? 0 : quiet + 1) await page.waitForTimeout(100);
}

(async () => {
  const browser = await playwright[ENGINE].launch(ENGINE === 'chromium' && process.env.AMLPRO_CHROME_CHANNEL ? {channel: process.env.AMLPRO_CHROME_CHANNEL} : {});
  console.log('engine: ' + ENGINE + ' ' + browser.version());
  const problems = new Map(), started = Date.now();
  const note = (at, [kind, where, detail]) => { const key = kind + ': ' + where + (detail ? ' (' + detail + ')' : ''); if (!problems.has(key)) problems.set(key, []); problems.get(key).push(at); };
  try {
    let session;
    for (const size of [{width: 1440, height: 900}, {width: 768, height: 1024}, {width: 360, height: 780}]) {
      const context = await browser.newContext({viewport: size, reducedMotion: 'reduce', serviceWorkers: 'block', storageState: session}), page = await context.newPage();
      page.setDefaultTimeout(15000);
      let measured = 0;
      const pending = new Set();
      page.on('request', r => pending.add(r));
      for (const done of ['requestfinished', 'requestfailed']) page.on(done, r => pending.delete(r));
      page.on('pageerror', e => { if (!(ENGINE === 'webkit' && /due to access control checks\.?$/.test(e.message))) note(size.width + ' px', ['page error', e.message, '']); });  // WebKit: see browser_lookup_flow.cjs
      await page.goto(base + '/dashboard/#wallet');
      if (!session) {
        await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
        await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
        await page.locator('#loginButton').click();
      }
      await page.locator('#appShell:not(.hidden)').waitFor();
      const notice = page.locator('#cookieNotice button');
      if (await notice.isVisible()) await notice.click();
      session = await context.storageState();
      const open = async name => { await page.evaluate(n => { location.hash = '#' + n; }, name); await page.locator(`.page.active[data-page="${name}"]`).waitFor(); };

      // Results on the two lookup pages and one open case, so their tables and controls are measured too.
      await page.locator('#walletNetwork option[value="bitcoin"]').waitFor({state: 'attached'});
      await page.locator('#walletNetwork').selectOption('bitcoin');
      await page.locator('#walletAddress').fill(WALLET);
      await page.locator('#walletGo').click();
      await page.locator('#walletResult:not(.hidden)').waitFor();
      await open('transaction');
      await page.locator('#txNetwork').selectOption('bitcoin');
      await page.locator('#txHash').fill(TX);
      await page.locator('#txLookup').click();
      await page.locator('#txResult:not(.hidden)').waitFor();
      const csrf = (await context.cookies()).find(c => c.name === 'amlpro_csrf');
      const made = await page.request.post(base + '/api/v1/cases', {headers: {'X-CSRF-Token': csrf.value}, data: {title: 'Layout check ' + size.width}});
      assert.equal(made.status(), 201);
      const {id} = await made.json();

      for (const name of PAGES) {
        await open(name);
        if (name === 'cases') await page.evaluate(i => openCase(i), id);
        await settle(page, pending);
        // Every part that stands behind a tab is measured too (S12.21); a page without tabs is one part.
        const parts = await page.evaluate(() => [...document.querySelectorAll('.page.active [data-pt-nav]:not(.hidden) [data-pt-tab]')].filter(b => b.checkVisibility()).map(b => [b.closest('[data-pt-nav]').dataset.ptNav, b.dataset.ptTab]));
        for (const [group, part] of parts.length ? parts : [[null, null]]) for (const theme of ['dark', 'light']) {
          if (group && theme === 'dark') { await page.evaluate(([g, k]) => globalThis.pageTabs.show(g, k), [group, part]); await settle(page, pending); measured++; }
          await page.evaluate(t => document.body.classList.toggle('light', t === 'light'), theme);
          for (const item of await page.evaluate(inspect)) note(`${name}${group ? ' (' + part + ')' : ''} ${size.width} ${theme}`, item);
          // The browser asks for reduced motion here, so nothing may keep moving (S12.20.05).
          for (const item of await page.evaluate(() => document.getAnimations().filter(a => a.playState === 'running' && a.effect.getComputedTiming().activeDuration > 100)
            .map(a => ['moves although reduced motion is set', a.effect.target?.id || a.effect.target?.className || 'element', a.animationName || a.transitionProperty || '']))) note(`${name} ${size.width} ${theme}`, item);
        }
      }
      await context.close();
      console.log(size.width + ' px: ' + PAGES.length + ' pages and ' + measured + ' parts behind tabs measured in both themes');
    }
  } finally { await browser.close(); }
  for (const [what, where] of problems) console.log(what + '\n    ' + where.length + ' time(s): ' + where.slice(0, 4).join(', '));
  console.log('Layout check took ' + Math.round((Date.now() - started) / 1000) + ' s, ' + problems.size + ' problem(s)');
  assert.equal(problems.size, 0, 'layout problems are listed above');
})();
