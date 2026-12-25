// AMLPro S12.15.01: one placeholder while a part of a page loads. It keeps the space, says what is happening, and stands still when the person asked for less motion.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const LATE = 130000;  // longer than app.js waits for an answer
  globalThis.loadingHtml = (what, lines = 3) => `<div class="ld" data-ld><p class="ld-text" role="status">Loading ${e(what)}…</p>${'<span class="ld-bar" aria-hidden="true"></span>'.repeat(Math.max(1, Math.min(lines, 6)))}</div>`;
  // Parts that their loaders always fill, by page. A part that may rightly stay empty is not listed.
  const PARTS = {
    cases: {caseRows: 'your cases'}, watchlist: {wlTable: 'your watchlist'}, customers: {cuList: 'your customers'}, analytics: {anTiles: 'the figures', anDaily: 'searches per day'},
    investigations: {invTable: 'your saved investigations'}, labels: {lbTable: 'the labels'}, sanctions: {snKv: 'the sanctions list', snVersions: 'the list versions'}, networks: {ncTable: 'the networks'},
    data: {dsTable: 'the data sources'}, playbooks: {pbList: 'the playbooks', tpList: 'your checklists'}, screen: {rrList: 'the risk rules', wpForm: 'the review policy'}, accountSecurity: {supList: 'your requests'},
    control: {ccmdOut: 'the administration areas', ccStats: 'the figures', ccUsage: 'usage', ccSecurity: 'security events', ccData: 'data and networks', ccBackup: 'backups', erOut: 'the evidence files', ccWorkload: 'the workload', ccThroughput: 'the case totals', ccStatement: 'the statement',
      ccLead: 'the lead times', ccErrors: 'errors', ccConfig: 'the configuration', ccPlans: 'the plans', pvTable: 'the providers', suaList: 'the support requests'}
  };
  function show(page) {
    if (page === 'control' && signedInUser.role !== 'super_admin') return;  // nothing is loaded there
    const fresh = [];
    for (const [id, what] of Object.entries(PARTS[page] || {})) {
      const box = document.getElementById(id);
      if (!box || box.childElementCount || box.textContent.trim()) continue;  // earlier content stays until the new answer is there
      const row = box.tagName === 'TBODY', body = globalThis.loadingHtml(what, page === 'control' ? 2 : 3);
      box.innerHTML = row ? `<tr data-ld-row><td colspan="20">${body}</td></tr>` : body;
      fresh.push(box);
    }
    if (fresh.length) setTimeout(() => fresh.forEach(box => { const p = box.querySelector('[data-ld]'); if (p) p.outerHTML = '<p class="hint" data-ld-late>This part has not loaded. Reload the page to try again; do not read it as empty.</p>'; }), LATE);
  }
  globalThis.loadingUi = {PARTS, show};
  document.addEventListener('DOMContentLoaded', () => {
    const now = () => { if (typeof signedInUser !== 'undefined' && signedInUser) show((location.hash || '#overview').slice(1)); };
    window.addEventListener('hashchange', now);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); now(); } }, 100);
  });
})();
