'use strict';
// The 3D demo on the Trace product page: its large bundle loads once, only near the demo and only on that page, and a clear text
// replaces it when it cannot load.
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

async function open(browser, product, available) {
  const page = await browser.newPage({viewport:{width:390, height:844}, reducedMotion:'reduce'});
  const state = {page, errors: [], imports: 0};
  page.on('pageerror', error => state.errors.push(error.message));
  const frontend = path.resolve(__dirname, '../../frontend');
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'https://demo.test') return route.abort();
    if (url.pathname.startsWith('/products/')) return route.fulfill({path:path.join(frontend, 'products.html')});
    const asset = url.pathname.replace(/^\/dashboard\//, '');
    if (asset === 'fundflow3d.bundle.js') {
      state.imports++;
      // Stand in for the renderer, so the check does not depend on graphics hardware.
      return available ? route.fulfill({contentType:'application/javascript', body:'window.demoLoads = (window.demoLoads || 0) + 1;'}) : route.abort();
    }
    if (/^(ffloader|products|product-visuals)\.js$|^(site|home|ffdemo)\.css$/.test(asset)) return route.fulfill({path:path.join(frontend, asset)});
    return route.abort();
  });
  await page.goto('https://demo.test/products/' + product);
  await page.locator('.pcaps').first().waitFor();
  return state;
}

(async () => {
  const browser = await chromium.launch({channel:process.env.AMLPRO_CHROME_CHANNEL || undefined});
  try {
    const trace = await open(browser, 'trace', true);
    assert.equal(trace.imports, 0, 'not loaded at the top of the page');
    await trace.page.locator('#ff3d').scrollIntoViewIfNeeded();
    await trace.page.waitForFunction(() => window.demoLoads > 0);
    assert.equal(await trace.page.evaluate(() => window.demoLoads), 1);
    assert.equal(trace.imports, 1); assert.deepEqual(trace.errors, []);

    const blocked = await open(browser, 'trace', false);
    await blocked.page.locator('#ff3d').scrollIntoViewIfNeeded();
    const fallback = blocked.page.locator('#ff3d .ff-fallback');
    await fallback.waitFor({state:'visible'});
    assert.equal(await fallback.getAttribute('role'), 'status'); assert.deepEqual(blocked.errors, []);

    const risk = await open(browser, 'risk', true);
    assert.ok(await risk.page.locator('#traceDemo').isHidden());
    await risk.page.evaluate(() => scrollTo(0, document.body.scrollHeight)); await risk.page.waitForTimeout(500);
    assert.equal(risk.imports, 0);
    console.log('Demo loader success, unavailable-bundle and other-product checks passed.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
