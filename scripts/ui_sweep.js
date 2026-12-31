// UI sweep: signs in (enrolling MFA on a fresh database), visits every dashboard section and the public pages at
// 1440 px and 360 px, and reports JS errors, console errors, failed API calls and horizontal page overflow.
// Local use only (never against production):
//   cd backend && AMLPRO_CASES_DB_PATH=/tmp/sweep.sqlite3 ENVIRONMENT=development \
//     AMLPRO_BOOTSTRAP_ADMIN_EMAIL=owner@example.test AMLPRO_BOOTSTRAP_ADMIN_PASSWORD='Test-Local-Pass-2026!' \
//     python -m uvicorn app.main:app --port 8765 &
//   node ../scripts/ui_sweep.js /tmp      # screenshots of each section at both widths go to /tmp
const { chromium } = require('playwright');
// This sweep uses a fresh local database. Only the shared CI run needs to reuse a test factor.
process.env.AMLPRO_BROWSER_ADMIN_TOTP_FILE ||= require('node:os').devNull;
const { completeAdminSecondFactor } = require('../backend/scripts/browser_admin_mfa.cjs');
const EMAIL = process.env.SWEEP_EMAIL || 'owner@example.test', PASSWORD = process.env.SWEEP_PASSWORD || 'Test-Local-Pass-2026!';
const SECTIONS = ['overview','wallet','transaction','graph','flow','history','crosschain','screen','sanctions','labels','scam','watchlist','safe','investigations','cases','playbooks','networks','data','control','central','assistant','osint'];
(async () => {
  const S = process.argv[2] || '.', BASE = process.env.SWEEP_BASE || 'http://127.0.0.1:8765';
  const url = new URL(BASE);
  if (!['http:', 'https:'].includes(url.protocol) || !['localhost','127.0.0.1','[::1]'].includes(url.hostname) || url.username || url.password)
    throw new Error('The UI sweep requires a loopback test server');
  const b = await chromium.launch(process.env.AMLPRO_CHROME_CHANNEL ? {channel: process.env.AMLPRO_CHROME_CHANNEL} : {});
  const report = [];
  try {
    const ctx = await b.newContext({ colorScheme: 'dark', viewport: { width: 1440, height: 860 } }); const p = await ctx.newPage();
    let cur = 'login'; const add = (kind, text) => report.push({ section: cur, kind, text: String(text).slice(0, 240) });
    p.on('pageerror', e => add('JS ERROR', e.message));
    p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) add('console', m.text()); });
    let sessionProbe = true;
    const inspectResponse = r => {
      const target = new URL(r.url());
      if (target.origin !== url.origin) return;
      // Only the first anonymous session probe should return 401.
      if (sessionProbe && target.pathname === '/api/v1/auth/me' && r.request().method() === 'GET') {
        sessionProbe = false;
        if (r.status() === 401) return;
      }
      if (r.status() >= 400) add('HTTP ' + r.status(), r.request().method() + ' ' + target.pathname);
    };
    p.on('response', inspectResponse);
    await p.goto(BASE + '/dashboard/'); await p.fill('#loginEmail', EMAIL); await p.fill('#loginPassword', PASSWORD);
    await p.locator('#loginButton').click();
    await completeAdminSecondFactor(p, PASSWORD);
    await p.locator('#appShell:not(.hidden)').waitFor();
    await p.locator('#workspaceSearch').waitFor({ state: 'attached' });
    await p.locator('#scopedTokenManager').waitFor({ state: 'attached' });
    await p.locator('#passkeyManager').waitFor({ state: 'attached' });
    const cookie = p.locator('#cookieNotice button');
    if (await cookie.isVisible()) await cookie.click();
    // Quick search: 0x + 64 hex is both a Sui/Aptos address and an EVM/Aptos transaction hash; both must be offered.
    cur = 'quick-search'; await p.evaluate(() => { location.hash = '#overview'; }); await p.waitForTimeout(800);
    await p.waitForFunction(() => typeof NETS !== 'undefined' && NETS.length > 0);
    await p.fill('#quickInput', '0x' + 'ab'.repeat(32)); await p.press('#quickInput', 'Enter');
    // The detector can still be pending while the other dashboard panels load.
    // Keep checking all required networks even if detection fails or times out.
    try {
      await p.locator('#quickChoices button, #quickMessage.error').first().waitFor({timeout: 15000});
    } catch (error) {
      if (error.name !== 'TimeoutError') throw error;
      add('QUICK SEARCH', 'no result or error within 15 seconds');
    }
    const qs = await p.evaluate(() => ({ wallets: [...document.querySelectorAll('#quickChoices [data-investigate]')].map(b => b.dataset.net),
      txs: [...document.querySelectorAll('#quickChoices [data-tx]')].map(b => b.dataset.net) }));
    console.log('quick search 0x+64hex:', JSON.stringify(qs));
    if (!qs.wallets.includes('sui') || !qs.wallets.includes('aptos') || !qs.txs.includes('ethereum') || !qs.txs.includes('aptos')) add('QUICK SEARCH', 'transaction-hash choices missing: ' + JSON.stringify(qs));
    await p.screenshot({ path: `${S}/sweep-quick-search.png` });
    cur = 'overview-workflows';
    const expectedRoutes = ['#wallet', '#transaction', '#flow', '#screen', '#graph', '#crosschain', '#cases', '#watchlist'];
    for (const width of [1440, 360]) {
      await p.setViewportSize({ width, height: width > 500 ? 860 : 844 });
      const routes = await p.locator('[data-overview-route]').evaluateAll(links => links.map(a => a.getAttribute('href')));
      if (JSON.stringify(routes) !== JSON.stringify(expectedRoutes)) add('OVERVIEW', `workflow shortcuts mismatch @${width}: ` + JSON.stringify(routes));
      const missingTargets = await p.evaluate(hrefs => hrefs.filter(h => !document.querySelector(`[data-page="${h.slice(1)}"]`)), routes);
      if (missingTargets.length) add('OVERVIEW', `workflow sections missing @${width}: ` + JSON.stringify(missingTargets));
    }
    // Phone menu: the sidebar slides in from the hamburger and closes after picking a section.
    await p.setViewportSize({ width: 360, height: 844 }); await p.waitForTimeout(300); cur = 'mobile-menu';
    await p.click('#sideToggle'); await p.waitForTimeout(400);
    if (!await p.evaluate(() => document.body.classList.contains('mobile-nav-open'))) add('MENU', 'hamburger did not open the menu');
    await p.screenshot({ path: `${S}/sweep-menu.png` });
    await p.click('.side a[href="#wallet"]'); await p.waitForTimeout(400);
    if (await p.evaluate(() => document.body.classList.contains('mobile-nav-open'))) add('MENU', 'menu stayed open after choosing a section');
    for (const w of [1440, 360]) {
      await p.setViewportSize({ width: w, height: w > 500 ? 860 : 844 });
      for (const s of SECTIONS) {
        cur = s + '@' + w; await p.evaluate(h => { location.hash = '#' + h; }, s); await p.waitForTimeout(1200);
        const selected = await p.locator('.page.active').getAttribute('data-page');
        if (selected !== s) add('ROUTE', 'expected ' + s + ', opened ' + selected);
        const ov = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        if (ov > 2) add('OVERFLOW', ov + 'px wider than viewport');
        await p.screenshot({ path: `${S}/sweep-${s}-${w}.png`, fullPage: false });
      }
    }
    cur = 'logout';
    await p.setViewportSize({ width: 1440, height: 860 });
    await p.locator('#logoutButton').click();
    await p.locator('#loginForm').waitFor();
    for (const id of ['workspaceSearch', 'clientCasesCard', 'scopedTokenManager', 'passkeyManager']) {
      if (await p.locator('#' + id).count()) add('SESSION', id + ' still present after sign-out');
    }
    for (const path of ['/', '/legal', '/dashboard/share.html']) { cur = path; const q = await ctx.newPage();
      q.on('pageerror', e => add('JS ERROR', e.message)); q.on('response', inspectResponse);
      for (const w of [1440, 360]) { await q.setViewportSize({ width: w, height: 860 }); await q.goto(BASE + path); await q.waitForTimeout(1200);
        const ov = await q.evaluate(() => document.documentElement.scrollWidth - window.innerWidth); if (ov > 2) add('OVERFLOW', `${ov}px @${w}`); } }
    const seen = new Set(); for (const r of report) { const k = r.kind + r.text + r.section.split('@')[1]; if (!seen.has(k)) { seen.add(k); console.log(`[${r.section}] ${r.kind}: ${r.text}`); } }
    console.log('TOTAL findings:', report.length); process.exitCode = report.length ? 1 : 0;
  } finally {
    await b.close();
  }
})();
