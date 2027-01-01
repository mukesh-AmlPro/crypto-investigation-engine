'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const { completeAdminSecondFactor } = require('./browser_admin_mfa.cjs');

const base = 'http://localhost:8765';
const route = base + '/api/v1/admin/development-progress';

// Check both roles with the existing loopback API and MFA sessions.
async function checkInbox(page, admin, signupRequests) {
  const size = page.viewportSize();
  const bell = page.locator('#notifBell');
  const panel = page.getByRole('dialog', {name: 'Notifications'});
  await bell.waitFor();
  for (const [width, height] of [[320, 320], [360, 740], [768, 900], [1440, 900]]) {
    await page.setViewportSize({width, height});
    // A short screen scrolled a little: the inbox must still open fully inside it.
    if (height < 540) await page.evaluate(() => scrollTo(0, 40));
    await bell.press('Enter');
    await panel.waitFor();
    if (admin) {
      await panel.getByText(/notification-fixture/).waitFor();
    } else {
      await panel.getByText('Browser fixture alert allowed').waitFor();
      assert.doesNotMatch(await panel.textContent(), /Sign-up request|notification-fixture/i);
    }
    assert.equal(await bell.getAttribute('aria-expanded'), 'true');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'notifAll');
    const box = await panel.evaluate(el => {
      const r = el.getBoundingClientRect();
      const fits = r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
        el.scrollWidth <= el.clientWidth + 1 && el.clientHeight > el.querySelector('.notif-head').offsetHeight;
      return {fits, left: r.left, right: r.right, top: r.top, bottom: r.bottom, scrollY,
        scrollWidth: el.scrollWidth, clientWidth: el.clientWidth, clientHeight: el.clientHeight,
        head: el.querySelector('.notif-head').offsetHeight};
    });
    assert.ok(box.fits, 'Notification inbox clipped at ' + width + ' x ' + height + ': ' + JSON.stringify(box));
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'notifClose');
    await page.keyboard.press(width === 320 ? 'Enter' : 'Escape');
    await panel.waitFor({state: 'hidden'});
    assert.equal(await bell.getAttribute('aria-expanded'), 'false');
    assert.ok(await bell.evaluate(el => el === document.activeElement));
  }
  assert.equal(signupRequests.length > 0, admin);
  await page.setViewportSize(size);
}

async function signIn(page, email, password, enroll) {
  const signupRequests = [];
  const signups = base + '/api/v1/auth/signups';
  page.on('request', request => {
    if (request.url().split('?')[0] === signups) signupRequests.push(request.method());
  });
  await page.goto(base + '/dashboard/');
  await page.locator('#loginEmail').fill(email);
  await page.locator('#loginPassword').fill(password);
  await page.locator('#loginButton').click();
  if (enroll) await completeAdminSecondFactor(page, password);
  await page.locator('#appShell:not(.hidden)').waitFor();
  await checkInbox(page, enroll, signupRequests);
}

async function checkProgress() {
  const browser = await chromium.launch();
  try {
    const viewer = await browser.newPage();
    assert.equal((await viewer.request.get(route)).status(), 401);
    assert.equal((await viewer.request.get(route + '/view')).status(), 401);
    await signIn(viewer, process.env.AMLPRO_BROWSER_TEST_EMAIL, process.env.AMLPRO_BROWSER_TEST_PASSWORD, false);
    assert.equal((await viewer.request.get(route)).status(), 403);
    assert.equal((await viewer.request.get(route + '/view')).status(), 403);

    const admin = await browser.newPage();
    await signIn(admin, process.env.AMLPRO_BOOTSTRAP_ADMIN_EMAIL, process.env.AMLPRO_BOOTSTRAP_ADMIN_PASSWORD, true);
    const data = await admin.request.get(route);
    assert.equal(data.status(), 200);
    assert.equal(data.headers()['cache-control'], 'no-store');
    const report = await data.json();
    assert.equal(report.milestones.length, 13);
    assert.equal(report.modules.length, 8);
    assert.equal(report.sections.length, 8);

    const view = await admin.goto(route + '/view');
    assert.equal(view.status(), 200);
    assert.equal(view.headers()['cache-control'], 'no-store');
    assert.equal(view.headers()['refresh'], '300');
    await admin.getByRole('heading', {name: 'AMLPro Development Progress'}).waitFor();
    await admin.locator('summary').filter({hasText: 'Billing and zero spending · Unverified'}).waitFor();
    for (const group of ['M0 Repository audit', 'AMLPro Trace ·']) {
      const summary = admin.locator('summary').filter({hasText: group});
      const firstTask = summary.locator('..').locator('li strong').first();
      await firstTask.waitFor({state: 'hidden'});
      await summary.click();
      await firstTask.waitFor({state: 'visible'});
      await summary.click();
      await firstTask.waitFor({state: 'hidden'});
    }
  } finally {
    await browser.close();
  }
}

checkProgress().catch(err => { console.error(err); process.exitCode = 1; });
