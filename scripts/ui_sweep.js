// UI sweep: signs in (enrolling MFA on a fresh database), visits every dashboard section and the public pages at
// 1366 px and 390 px, and reports JS errors, console errors, failed API calls and horizontal page overflow.
// Local use only (never against production):
//   cd backend && AMLPRO_CASES_DB_PATH=/tmp/sweep.sqlite3 ENVIRONMENT=development \
//     AMLPRO_BOOTSTRAP_ADMIN_EMAIL=owner@example.test AMLPRO_BOOTSTRAP_ADMIN_PASSWORD='Test-Local-Pass-2026!' \
//     python -m uvicorn app.main:app --port 8765 &
//   node ../scripts/ui_sweep.js /tmp      # screenshots of each section at 390 px go to /tmp
const { chromium } = require('playwright'); const crypto = require('crypto');
function totp(b32) {
  const a = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; let bits = '';
  for (const c of b32.replace(/[\s=]/g, '').toUpperCase()) bits += a.indexOf(c).toString(2).padStart(5, '0');
  const key = Buffer.from(bits.match(/.{8}/g).map(b => parseInt(b, 2)));
  const ctr = Buffer.alloc(8); ctr.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = crypto.createHmac('sha1', key).update(ctr).digest(); const o = h[19] & 15;
  return String(((h.readUInt32BE(o) & 0x7fffffff) % 1e6)).padStart(6, '0');
}
let SECRET = '';
const EMAIL = process.env.SWEEP_EMAIL || 'owner@example.test', PASSWORD = process.env.SWEEP_PASSWORD || 'Test-Local-Pass-2026!';
const SECTIONS = ['overview','wallet','transaction','graph','flow','history','crosschain','screen','sanctions','labels','scam','watchlist','safe','investigations','cases','playbooks','networks','data','control'];
(async () => {
  const S = process.argv[2] || '.', BASE = process.env.SWEEP_BASE || 'http://127.0.0.1:8765'; const b = await chromium.launch(); const report = [];
  const ctx = await b.newContext({ viewport: { width: 1366, height: 860 } }); const p = await ctx.newPage();
  let cur = 'login'; const add = (kind, text) => report.push({ section: cur, kind, text: String(text).slice(0, 240) });
  p.on('pageerror', e => add('JS ERROR', e.message));
  p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) add('console', m.text()); });
  p.on('response', r => { if (r.status() >= 400 && r.url().startsWith(BASE)) add('HTTP ' + r.status(), r.request().method() + ' ' + r.url().replace(BASE, '')); });
  await p.goto(BASE + '/dashboard/'); await p.fill('#loginEmail', EMAIL); await p.fill('#loginPassword', PASSWORD);
  await p.click('#loginButton'); await p.waitForTimeout(1500);
  if (await p.isVisible('#enrollPanel')) {  // fresh database: enrol MFA like a real Super Admin
    await p.fill('#enrollPassword', PASSWORD); await p.click('#enrollStart'); await p.waitForTimeout(800);
    SECRET = (await p.textContent('#enrollSecret')).trim(); await p.fill('#enrollCode', totp(SECRET)); await p.click('#enrollConfirm');
    await p.waitForTimeout(800); await p.click('#enrollDone'); await p.waitForTimeout(4000);
  }
  console.log('signed in:', await p.isVisible('#appShell'));
  // Quick search: 0x + 64 hex is both a Sui/Aptos address and an EVM/Aptos transaction hash; both must be offered.
  cur = 'quick-search'; await p.evaluate(() => { location.hash = '#overview'; }); await p.waitForTimeout(800);
  await p.fill('#quickInput', '0x' + 'ab'.repeat(32)); await p.press('#quickInput', 'Enter'); await p.waitForTimeout(1200);
  const qs = await p.evaluate(() => ({ wallets: [...document.querySelectorAll('#quickChoices [data-investigate]')].map(b => b.dataset.net),
    txs: [...document.querySelectorAll('#quickChoices [data-tx]')].map(b => b.dataset.net) }));
  console.log('quick search 0x+64hex:', JSON.stringify(qs));
  if (!qs.wallets.includes('sui') || !qs.txs.includes('ethereum') || !qs.txs.includes('aptos')) add('QUICK SEARCH', 'transaction-hash choices missing: ' + JSON.stringify(qs));
  await p.screenshot({ path: `${S}/sweep-quick-search.png` });
  cur = 'overview-workflows';
  const expectedRoutes = ['#wallet', '#transaction', '#flow', '#screen'];
  for (const width of [1366, 390]) {
    await p.setViewportSize({ width, height: width > 500 ? 860 : 844 });
    const routes = await p.$eval('[data-overview-route]', links => links.map(a => a.getAttribute('href')));
    if (JSON.stringify(routes) !== JSON.stringify(expectedRoutes)) add('OVERVIEW', `workflow shortcuts mismatch @${width}: ` + JSON.stringify(routes));
    const missingTargets = await p.evaluate(hrefs => hrefs.filter(h => !document.querySelector(`[data-page="${h.slice(1)}"]`)), routes);
    if (missingTargets.length) add('OVERVIEW', `workflow sections missing @${width}: ` + JSON.stringify(missingTargets));
  }
  // Phone menu: the sidebar slides in from the hamburger and closes after picking a section.
  await p.setViewportSize({ width: 390, height: 844 }); await p.waitForTimeout(300); cur = 'mobile-menu';
  await p.click('#sideToggle'); await p.waitForTimeout(400);
  if (!await p.evaluate(() => document.body.classList.contains('mobile-nav-open'))) add('MENU', 'hamburger did not open the menu');
  await p.screenshot({ path: `${S}/sweep-menu.png` });
  await p.click('.side a[href="#wallet"]'); await p.waitForTimeout(400);
  if (await p.evaluate(() => document.body.classList.contains('mobile-nav-open'))) add('MENU', 'menu stayed open after choosing a section');
  for (const w of [1366, 390]) {
    await p.setViewportSize({ width: w, height: w > 500 ? 860 : 844 });
    for (const s of SECTIONS) {
      cur = s + '@' + w; await p.evaluate(h => { location.hash = '#' + h; }, s); await p.waitForTimeout(1200);
      const ov = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (ov > 2) add('OVERFLOW', ov + 'px wider than viewport');
      if (w === 390) await p.screenshot({ path: `${S}/sweep-${s}.png`, fullPage: false });
    }
  }
  for (const path of ['/', '/legal', '/dashboard/share.html']) { cur = path; const q = await ctx.newPage();
    q.on('pageerror', e => add('JS ERROR', e.message)); q.on('response', r => { if (r.status() >= 400 && r.url().startsWith(BASE)) add('HTTP ' + r.status(), r.url().replace(BASE, '')); });
    for (const w of [1366, 390]) { await q.setViewportSize({ width: w, height: 860 }); await q.goto(BASE + path); await q.waitForTimeout(1200);
      const ov = await q.evaluate(() => document.documentElement.scrollWidth - window.innerWidth); if (ov > 2) add('OVERFLOW', `${ov}px @${w}`); } }
  const seen = new Set(); for (const r of report) { const k = r.kind + r.text + r.section.split('@')[1]; if (!seen.has(k)) { seen.add(k); console.log(`[${r.section}] ${r.kind}: ${r.text}`); } }
  console.log('TOTAL findings:', report.length); await b.close(); process.exit(report.some(r => r.kind !== 'HTTP 401') ? 1 : 0);
})();
