'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

async function exercise(browser, available) {
  const page = await browser.newPage({viewport:{width:390, height:844}, reducedMotion:'reduce'});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const frontend = path.resolve(__dirname, '../../frontend');
  let imports = 0;
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'https://demo.test') return route.abort();
    if (url.pathname === '/') return route.fulfill({path:path.join(frontend, 'home.html')});
    if (url.pathname === '/dashboard/ffloader.js') return route.fulfill({path:path.join(frontend, 'ffloader.js')});
    if (url.pathname === '/dashboard/fundflow3d.bundle.js') {
      imports++;
      if (!available) return route.abort();
      // Stand in for the renderer and count activations independently of graphics hardware.
      return route.fulfill({contentType:'application/javascript', body: `
        window.replays = 0;
        document.querySelector('[data-demo-trace]').addEventListener('click', () => window.replays++);
      `});
    }
    return route.abort();
  });
  await page.goto('https://demo.test/');
  await page.locator('[data-demo-trace]').first().evaluate(button => { button.click(); button.click(); });
  if (available) {
    await page.waitForFunction(() => window.replays > 0);
    assert.equal(await page.evaluate(() => window.replays), 1);
  } else {
    const fallback = page.locator('#ff3d .ff-fallback');
    await fallback.waitFor({state:'visible'});
    assert.equal(await fallback.getAttribute('role'), 'status');
    await page.locator('#q').fill('synthetic sample');
    assert.equal(await page.locator('#q').inputValue(), 'synthetic sample');
    assert.ok(await page.locator('[data-demo-trace]').first().isEnabled());
  }
  assert.equal(imports, 1);
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({channel:process.env.AMLPRO_CHROME_CHANNEL || undefined});
  try {
    await exercise(browser, true);
    await exercise(browser, false);
    console.log('Demo loader success and unavailable-bundle checks passed.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
