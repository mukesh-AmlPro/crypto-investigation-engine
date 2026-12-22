'use strict';
const assert = require('node:assert/strict');

async function tapVisible(control, viewport) {
  await control.scrollIntoViewIfNeeded();
  const box = await control.boundingBox();
  assert.ok(box && box.width > 0 && box.height > 0 &&
    box.x >= -1 && box.x + box.width <= viewport.width + 1 &&
    box.y >= -1 && box.y + box.height <= viewport.height + 1,
    'Mobile finding control must fit on screen after scrolling');
  await control.tap();
}

async function checkReducedMotion(page, selector) {
  const workspace = page.locator(selector);
  await workspace.waitFor({state: 'visible'});
  assert.equal(await workspace.evaluate(el => getComputedStyle(el).animationName), 'none');
}

async function checkFinding(base, page, activate) {
  await page.goto(base + '/dashboard/#cases');
  await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
  await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
  await page.locator('#loginButton').click();
  await page.locator('#appShell:not(.hidden)').waitFor();
  await checkReducedMotion(page, '.page.active[data-page="cases"]');
  const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'amlpro_csrf');
  assert.ok(csrf);
  const created = await page.request.post(base + '/api/v1/cases', {
    headers: {'X-CSRF-Token': csrf.value},
    data: {title: 'Trace AI browser fixture'}
  });
  assert.equal(created.status(), 201);
  const {id} = await created.json();
  await page.evaluate(async caseId => {
    await openCase(caseId);
    const source = 'Browser fixture node';
    const retrieved_at = '2026-12-09T00:00:00Z';
    const hash = 'ab'.repeat(32);
    const profile = {
      network: 'bitcoin', network_name: 'Bitcoin', address: '1BoatSLRHtKNngkdXEeobR76b53LETtpyT',
      counterparty_count: 0, counterparties: [], volumes: [], labels: [], sources: [], limitations: [],
      risk: {band: 'Unverified', factors: [], overrides: []},
      sanctions: {classification: 'Insufficient data'},
      exposure: {direct_sanctioned: [], direct_high_risk: []},
      behaviour: {triggered_count: 0, indicators: []},
      assistant: {
        methodology_version: 'fixture',
        checked: [], notice: 'Synthetic browser evidence',
        evidence: [{id: 'E1', tx_hash: hash, source, retrieved_at}],
        findings: [{
          title: 'Browser fixture lead', why: 'Fixture transfer', rule: 'Fixture rule',
          confidence: 'Low', confidence_basis: 'One sample',
          supporting_transactions: [hash], evidence: [], evidence_ids: ['E1'],
          alternative_explanations: ['Fixture alternative'], data_gaps: ['Next page unavailable'],
          provenance: {network: 'bitcoin', sources: [source], retrieved_at,
            coverage: {transfers_analysed: 1, complete_history: false}}
        }]
      }
    };
    W = {profile, rows: [], page: 0, cursor: null};
    location.hash = '#' + document.getElementById('wAssistant').closest('[data-page]').dataset.page;
    await openCase(caseId);
    renderWallet(profile);
  }, id);

  assert.equal(await page.evaluate(() => selectedCaseId), id, 'The browser fixture must have an active case before saving the finding');
  await checkReducedMotion(page, '.page.active:has(#wAssistant)');
  await activate(page.locator('#wAssistant details.ind > summary').filter({hasText: 'Browser fixture lead'}));
  const addFinding = page.getByRole('button', {name: 'Add finding to case'});
  assert.equal(await addFinding.isEnabled(), true, 'The evidence-backed finding action must be enabled');
  const posted = page.waitForResponse(response => response.request().method() === 'POST' &&
    new URL(response.url()).pathname === '/api/v1/cases/' + id + '/findings');
  await activate(addFinding);
  assert.equal((await posted).status(), 201);
  const report = await page.request.get(base + '/api/v1/cases/' + id + '/report?format=json');
  assert.equal(report.status(), 200);
  const {findings} = await report.json();
  assert.equal(findings['Verified fact'].length, 0);
  const body = findings['Automated finding'][0].text;
  for (const evidence of ['E1', 'ab'.repeat(32), 'Browser fixture node', 'partial or unverified history', 'Next page unavailable']) {
    assert.ok(body.includes(evidence), 'Export lost an expected evidence field');
  }
}

async function checkTraceReport() {
  const { chromium } = require('playwright');
  const base = 'http://localhost:8765';
  const browser = await chromium.launch();
  try {
    const viewport = {width: 360, height: 800};
    const mobile = await browser.newPage({viewport, isMobile: true, hasTouch: true, reducedMotion: 'reduce'});
    await checkFinding(base, mobile, control => tapVisible(control, viewport));
    await mobile.close();
    const page = await browser.newPage({reducedMotion: 'reduce'});
    await checkFinding(base, page, control => control.click());

    // Exercise the real canvas without submitting a wallet to a provider.
    await page.goto(base + '/dashboard/#flow');
    const address = page.locator('#fcAddr');
    await page.locator('#tvTab-graph').waitFor({timeout: 10000});
    await address.fill('unsent browser fixture');
    for (const width of [1440, 360]) {
      await page.setViewportSize({width, height: 900});
      const form = await page.locator('#fcForm').boundingBox();
      const graph = await page.locator('#fcWrap').boundingBox();
      assert.ok(form && graph, 'Trace parameters and graph should be visible');
      if (width === 1440) assert.ok(form.x + form.width <= graph.x + 1, 'Expected left rail');
      else assert.ok(form.y + form.height <= graph.y + 1, 'Expected stacked controls');
      assert.ok(await address.evaluate(input => input.labels.length > 0));
      await page.locator('#tvTab-graph').focus();
      await page.keyboard.press('ArrowRight');
      await page.locator('#tvPanel').waitFor({timeout: 5000});
      await page.keyboard.press('ArrowLeft');
      await page.locator('#fcWrap').waitFor({timeout: 5000});
      assert.equal(await address.inputValue(), 'unsent browser fixture');
      console.log('Trace layout and keyboard navigation passed at ' + width + 'px');
    }
    await page.evaluate(() => {
      const from = '0x' + '1'.repeat(40), to = '0x' + '2'.repeat(40);
      const record = {from, to, asset: 'ETH', amount: '1', tx_hash: '0x' + '3'.repeat(64),
        timestamp: '2026-12-09T10:00:00Z', block: 123456, source: 'Fixture provider',
        retrieved_at: '2026-12-09T10:01:00Z'};
      openCanvasFromTrace('ethereum', from, [record, {...record, asset: 'USDC', tx_hash: '', source: null}]);
      FC.cache.set(FC.seed, {transfers: [...FC.tx.values()], node_info: {}, coverage_note: 'Partial history'});
    });
    const edge = page.locator('#fcEdges [data-edge]').first();
    const panel = page.locator('#fcPanel');
    const cards = panel.locator('.fc-evidence');
    await edge.waitFor();
    await checkReducedMotion(page, '.page.active:has(#fcWrap)');
    await page.emulateMedia({reducedMotion: 'no-preference'});
    assert.equal(await page.locator('.page.active:has(#fcWrap)').evaluate(el => getComputedStyle(el).animationName), 'workspace-enter');
    for (const width of [1440, 360]) {
      await page.setViewportSize({width, height: 900});
      for (const light of [false, true]) {
        await page.evaluate(on => { document.body.classList.toggle('light', on); fcFit(); }, light);
        await page.locator('#fcNodes [data-node]').first().press('Enter');
        await panel.locator('#fcRelFind').waitFor({timeout: 5000});
        const graph = await page.locator('#fcWrap').boundingBox(), drawer = await panel.boundingBox();
        assert.ok(width === 1440 ? graph.x + graph.width <= drawer.x + 1 : graph.y + graph.height <= drawer.y + 1);
        await panel.press('Escape');
        await edge.press('Enter');
        assert.equal(await cards.count(), 2);
        assert.match(await cards.first().innerText(), /Observed[\s\S]*123456[\s\S]*Fixture provider/);
        assert.match(await cards.last().innerText(), /Unverified[\s\S]*missing transaction hash/);
        assert.equal(await cards.locator('button[data-tx]').count(), 1);
        assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
        await panel.press('Escape');
        assert.ok(await edge.evaluate(el => el === document.activeElement));
      }
    }
    await edge.press('Enter');
    await page.locator('#fcFiltersBtn').click();
    await page.locator('#fcAsset').selectOption('ETH');
    assert.equal(await cards.count(), 1);
    assert.equal(await edge.locator('path.ln').getAttribute('stroke-dasharray'), null);
    await cards.locator('[data-fcrmtx]').click();
    assert.ok(await panel.isHidden(), 'The last visible transfer must close its evidence');
    await page.locator('#fcAsset').selectOption('USDC');
    assert.ok(await edge.locator('path.ln').getAttribute('stroke-dasharray'));
    console.log('Trace evidence, keyboard focus, themes and filtered removal passed');
  } finally {
    await browser.close();
  }
}

module.exports = {tapVisible};
if (require.main === module) checkTraceReport().catch(err => { console.error(err); process.exitCode = 1; });
