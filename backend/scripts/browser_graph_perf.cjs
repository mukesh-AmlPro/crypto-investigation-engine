'use strict';
// S12.20.04: how the fund-flow canvas answers with many addresses, in Chrome with a processor slowed down four times, against the local server.
// The graphs are invented (a tree where each address sent three transfers to each of three others); no chain data, labels or attribution.
//   draw   the whole canvas drawn again (fcRender) until the next picture
//   pan    one step of moving the view, until the next picture (middle of the steps)
//   drag   one step of dragging the root address, until the next picture (middle of the steps)
//   near_draw  the whole canvas drawn again at 100 % zoom around the root; above 300 addresses only what is near the screen is drawn
// Each is measured with the whole graph on the screen ("fit", names not painted below FC_FAR_ZOOM) and at 100 % zoom.
// It fails when the middle of the runs is over a budget. A fixed piece of work is timed first, as in browser_vitals.cjs: on a slower computer the times
// get that much more room, at most four times. These are laboratory values: a slowed-down desktop browser is not a phone.
const assert = require('node:assert/strict');
const base = process.env.AMLPRO_LOOKUP_URL || 'http://localhost:8766', RUNS = Number(process.env.AMLPRO_GRAPH_RUNS || 3), SLOW = 4, WORK_MS = 130;
const SIZES = (process.env.AMLPRO_GRAPH_SIZES || '300,1000,2000').split(',').map(Number);
// milliseconds, for the largest graph; docs/PERFORMANCE_BUDGETS.md says how they were chosen
const BUDGETS = {2000: {draw: 2500, fit_pan: 200, fit_drag: 200, near_draw: 1000, near_pan: 120, near_drag: 120}};

async function work(browser) {
  const page = await browser.newPage(); await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', {rate: SLOW});
  const ms = await page.evaluate(() => { const times = []; for (let r = 0; r < 5; r++) { const t = performance.now(), list = []; for (let i = 0; i < 60000; i++) list.push('x' + (i * 7919 % 60000)); list.sort(); document.body.innerHTML = list.slice(0, 2000).map(x => '<p>' + x + '</p>').join(''); document.body.offsetHeight; times.push(performance.now() - t); } return times.sort((a, b) => a - b)[2]; });
  await page.close(); return ms;
}

// Runs in the page.
async function measureCanvas(size) {
  const hex = i => '0x' + i.toString(16).padStart(40, '0'), edges = [];
  let h = 0;
  for (let i = 1; i < size; i++) {
    const parent = Math.floor((i - 1) / 3);
    for (let k = 0; k < 3; k++) edges.push({from: hex(parent), to: hex(i), amount: String(i + k), asset: 'TEST', tx_hash: '0x' + (h++).toString(16).padStart(64, '0'),
      timestamp: '2026-01-01T00:00:00Z', source: 'browser_graph_perf fixture', retrieved_at: '2026-12-01T00:00:00Z'});
  }
  const frame = () => new Promise(r => requestAnimationFrame(() => setTimeout(r, 0)));
  const middle = list => list.sort((a, b) => a - b)[Math.floor(list.length / 2)];
  openCanvasFromTrace('ethereum', hex(0), edges);
  for (let i = 0; i < 200 && FC.nodes.size < size; i++) await frame();
  await new Promise(r => setTimeout(r, 100)); await frame();
  const steps = async move => { const times = []; for (let s = 0; s < 9; s++) { const t = performance.now(); move(s); await frame(); times.push(performance.now() - t); } return Math.round(middle(times)); };
  const root = FC.nodes.get(FC.seed), ids = new Set([FC.seed]);
  const pan = () => steps(s => { FC.view.x += s % 2 ? -6 : 6; fcApplyView(); });
  const drag = () => steps(s => { root.y += s % 2 ? -6 : 6; fcRenderDrag(ids); });
  const t = performance.now(); fcRender(); await frame();
  const out = {addresses: FC.nodes.size, transfers: FC.tx.size, draw: Math.round(performance.now() - t), zoom: +FC.view.k.toFixed(3),
    far: $('fcSvg').classList.contains('fc-far')};
  out.fit_pan = await pan(); out.fit_drag = await drag();
  FC.view = {k: 1, x: $('fcWrap').clientWidth / 2 - root.x, y: $('fcWrap').clientHeight / 2 - root.y}; fcApplyView(); await frame();
  const t2 = performance.now(); fcRender(); await frame(); out.near_draw = Math.round(performance.now() - t2);
  out.near_drawn = $('fcNodes').querySelectorAll('[data-node]').length;
  out.near_pan = await pan(); out.near_drag = await drag();
  return out;
}

async function main() {
  const {chromium} = require('playwright');
  const browser = await chromium.launch(), context = await browser.newContext({viewport: {width: 1440, height: 900}}), page = await context.newPage();
  const errors = []; page.on('pageerror', e => errors.push(e.message)); page.setDefaultTimeout(60000);
  await page.goto(base + '/dashboard/#flow');
  await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL); await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
  await page.locator('#loginButton').click(); await page.locator('#appShell:not(.hidden)').waitFor();
  await page.evaluate(() => { location.hash = '#flow'; }); await page.locator('#fcWrap').waitFor({state: 'visible'});
  const more = Math.min(4, Math.max(1, await work(browser) / WORK_MS));
  await (await context.newCDPSession(page)).send('Emulation.setCPUThrottlingRate', {rate: SLOW});
  const failures = [], table = [];
  for (const size of SIZES) {
    const runs = [];
    for (let r = 0; r < RUNS; r++) runs.push(await page.evaluate(measureCanvas, size));
    const keys = ['draw', 'fit_pan', 'fit_drag', 'near_draw', 'near_pan', 'near_drag'];
    const mid = {...runs[0], ...Object.fromEntries(keys.map(k => [k, runs.map(x => x[k]).sort((a, b) => a - b)[Math.floor(runs.length / 2)]]))};
    table.push(mid);
    assert.equal(mid.addresses, size, 'every invented address is on the canvas');
    for (const [k, max] of Object.entries(BUDGETS[size] || {})) if (mid[k] > max * more) failures.push(`${size} addresses: ${k} is ${mid[k]} ms, the budget is ${Math.round(max * more)} ms`);
  }
  await browser.close();
  console.log(`fixed work: room ${more.toFixed(2)} times`);
  console.table(table);
  assert.deepEqual(errors, [], 'no page errors');
  assert.deepEqual(failures, [], failures.join('\n'));
  console.log('graph performance inside the budgets');
}

if (require.main === module) main().catch(e => { console.error(e.message || e); process.exit(1); });
module.exports = {measureCanvas, BUDGETS};
