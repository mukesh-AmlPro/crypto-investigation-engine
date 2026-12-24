'use strict';
// The sample investigation on the homepage: five views, usable with the keyboard, one visible at a time, no clipping on a phone.
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({channel: process.env.AMLPRO_CHROME_CHANNEL || undefined});
  try {
    const page = await browser.newPage({reducedMotion: 'reduce'}), errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const frontend = path.resolve(__dirname, '../../frontend');
    // Serve only local assets. No account, providers or live findings are needed.
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== 'https://tour.test') return route.abort();
      const asset = url.pathname === '/' ? 'home.html' : url.pathname.replace(/^\/dashboard\//, '');
      if (!/^(home\.html|(home|heroflow|product-visuals)\.js|[a-z0-9-]+\.css|fonts\/[a-z0-9-]+\.woff2)$/.test(asset)) return route.abort();
      return route.fulfill({path: path.join(frontend, asset)});
    });
    await page.goto('https://tour.test/');
    const tabs = page.getByRole('tablist', {name:'Sample investigation'}).getByRole('tab'), panel = page.locator('#expPanel');
    assert.equal(await tabs.count(), 5);
    for (const width of [360, 768, 1440]) {
      await page.setViewportSize({width, height: 820});
      await tabs.first().focus(); await page.keyboard.press('Home');
      const seen = new Set();
      for (let i = 0; i < 5; i++) {
        const tab = tabs.nth(i);
        assert.equal(await tab.getAttribute('aria-selected'), 'true');
        assert.ok(await tab.evaluate(el => el === document.activeElement));
        assert.equal(await panel.getAttribute('aria-labelledby'), await tab.getAttribute('id'));
        assert.match(await panel.innerText(), /not live data/); seen.add(await panel.innerHTML());
        const bounds = await tab.boundingBox();
        assert.ok(bounds.x >= -4 && bounds.x + bounds.width <= width + 4, `Tab ${i} clipped at ${width} ${JSON.stringify(bounds)}`);
        await page.keyboard.press('ArrowRight');
      }
      assert.equal(seen.size, 5);
      assert.equal(await tabs.first().getAttribute('aria-selected'), 'true');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'no sideways page scroll at ' + width);
    }
    assert.equal(await page.locator('#heroFlow .hf-n').count(), 7);
    await page.locator('[data-hf="3d"]').click(); assert.equal(await page.locator('[data-hf="3d"]').getAttribute('aria-pressed'), 'true');
    assert.deepEqual(errors, []);
    console.log('Sample investigation passed with the keyboard at 360, 768 and 1440px.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
