'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

async function checkTour() {
  const browser = await chromium.launch({channel: process.env.AMLPRO_CHROME_CHANNEL || undefined});
  try {
    const page = await browser.newPage({reducedMotion: 'reduce'});
    const frontend = path.resolve(__dirname, '../../frontend');
    // Serve only local assets. No account, providers or live findings are needed.
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== 'https://tour.test') return route.abort();
      const asset = url.pathname === '/' ? 'home.html' : url.pathname.replace(/^\/dashboard\//, '');
      if (!/^(tour\.js|home\.html|[a-z0-9-]+\.css|fonts\/[a-z0-9-]+\.woff2)$/.test(asset)) return route.abort();
      return route.fulfill({path: path.join(frontend, asset)});
    });
    await page.goto('https://tour.test/');
    const tabs = page.getByRole('tablist', {name:'Product tour'}).getByRole('tab');
    const pause = page.locator('#tourPause');
    assert.equal(await tabs.count(), 8);
    assert.ok(await pause.isHidden());
    for (const width of [360, 768, 1440]) {
      await page.setViewportSize({width, height: 820});
      await tabs.first().focus();
      await page.keyboard.press('Home');
      for (let i = 0; i < 8; i++) {
        const tab = tabs.nth(i);
        assert.equal(await tab.getAttribute('aria-selected'), 'true');
        assert.ok(await tab.evaluate(el => el === document.activeElement));
        const panel = page.locator('#' + await tab.getAttribute('aria-controls'));
        assert.ok(await panel.isVisible());
        assert.equal(await panel.getAttribute('aria-labelledby'), await tab.getAttribute('id'));
        const visible = await page.locator('#tour [role="tabpanel"]:visible').evaluateAll(nodes => nodes.map(n => [n.id,n.hidden,getComputedStyle(n).display,n.className]));
        assert.equal(visible.length, 1, JSON.stringify(visible));
        const bounds = await tab.boundingBox();
        assert.ok(bounds.x >= -1 && bounds.x + bounds.width <= width + 1, 'Tab ' + i + ' clipped at ' + width + JSON.stringify(bounds));
        await page.keyboard.press('ArrowRight');
      }
      assert.equal(await tabs.first().getAttribute('aria-selected'), 'true');
    }
    await page.emulateMedia({reducedMotion:'no-preference'});
    await pause.waitFor({state:'visible'});
    await pause.click();
    assert.equal(await pause.getAttribute('aria-pressed'), 'true');
    await page.keyboard.press('End');
    assert.equal(await tabs.first().getAttribute('aria-selected'), 'true');
    console.log('Eight keyboard-accessible tour panels passed at 360, 768 and 1440px.');
  } finally {
    await browser.close();
  }
}
checkTour().catch(error => { console.error(error); process.exitCode = 1; });
