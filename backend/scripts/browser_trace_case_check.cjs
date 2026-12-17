'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function checkTraceReport() {
  const base = 'http://localhost:8765';
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.goto(base + '/dashboard/#cases');
    await page.locator('#loginEmail').fill(process.env.AMLPRO_BROWSER_TEST_EMAIL);
    await page.locator('#loginPassword').fill(process.env.AMLPRO_BROWSER_TEST_PASSWORD);
    await page.locator('#loginButton').click();
    await page.locator('#appShell:not(.hidden)').waitFor();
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
    await page.locator('#wAssistant details.ind > summary').filter({hasText: 'Browser fixture lead'}).click();
    const addFinding = page.getByRole('button', {name: 'Add finding to case'});
    assert.equal(await addFinding.isEnabled(), true, 'The evidence-backed finding action must be enabled');
    const posted = page.waitForResponse(response => response.request().method() === 'POST' &&
      new URL(response.url()).pathname === '/api/v1/cases/' + id + '/findings');
    await addFinding.click();
    assert.equal((await posted).status(), 201);
    const report = await page.request.get(base + '/api/v1/cases/' + id + '/report?format=json');
    assert.equal(report.status(), 200);
    const {findings} = await report.json();
    assert.equal(findings['Verified fact'].length, 0);
    const body = findings['Automated finding'][0].text;
    for (const evidence of ['E1', 'ab'.repeat(32), 'Browser fixture node', 'partial or unverified history', 'Next page unavailable']) {
      assert.ok(body.includes(evidence), 'Export lost an expected evidence field');
    }
  } finally {
    await browser.close();
  }
}

checkTraceReport().catch(err => { console.error(err); process.exitCode = 1; });
