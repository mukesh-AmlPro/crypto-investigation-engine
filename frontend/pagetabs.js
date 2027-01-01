// AMLPro S12.21: the parts of a long page as tabs. Every element keeps its id and its place in the page; a part that is not chosen is only not shown.
// What is not named here is always shown. Whoever scrolls or moves the focus to something in another part opens that part first, so links,
// shortcuts and the other scripts keep working without knowing about the tabs.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const card = id => `.card:has(#${id})`, role = r => `#caseMembersPanel > [data-role="${r}"]`;
  // group: page (a part can also be a link to a part of another page), what it is, where the tabs stand (top of the page, or after or before an element; move: the parts are put below the tabs), and for each part its name and its elements
  const GROUPS = {
    overview: {page: 'overview', label: 'Parts of the overview', top: true, tabs: {
      home: ['Command centre', ['.page > .ov-hero', '#dash-overview']], work: ['My work and health', ['.page > .ov-kpis', '#ovPanels', '.page > .notice']],
      tools: ['All tools', ['#modMap', '.page > .overview-workflow-head', '.page > .overview-workflows']]}},
    labels: {page: 'labels', label: 'Parts of the label page', top: true, tabs: {
      search: ['Search labels', ['.page > .card:has(#lbTable)', '.page > .card:has(#sourceDivergenceHeading)']], review: ['Waiting for review', ['#lbQueueCard', '#srCard', '.page > [data-label-dispute-board]']],
      add: ['Add and import', ['.page > .two:has(#lbForm)', '.page > .card:has(#apBody)']], own: ['Your lists and sharing', ['#olCard', '#shCard']]}},
    data: {page: 'data', label: 'Parts of the data page', top: true, tabs: {
      sources: ['Sources and terms', ['.page > .card:has(#dsTable)']], versions: ['List versions', ['#listVersions']], sets: ['Imported datasets', ['.page > .card:has(#dsDatasets)']],
      database: ['Database', ['#dbiCard']], checks: ['Source checks', ['.page > .card:has(#dsHealth)']]}},
    account: {page: 'accountSecurity', label: 'Parts of your account', top: true, tabs: {
      signin: ['Sign-in and sessions', ['#accountSecurityCard > .sectionhead', '#accountSecurityCard > .grid', '#accountSecurityCard > div:has(#sessionList)']], plan: ['Plan and usage', ['#planUsage', '.page > .card:has(#planHistory)']],
      keys: ['Passkeys and tokens', ['#passkeyManager', '#scopedTokenManager']], help: ['Help', ['#supportCard']]}},
    wallet: {page: 'wallet', label: 'Parts of the wallet result', after: '#walletResult > .card:has(#wTitle)', tabs: {
      overview: ['Overview', ['#xvDash', '#walletResult > .card:has(#wAssistant)', '#activity']],
      risk: ['Risk and exposure', ['#walletResult > .two:has(#wRisk)', '#wDelegation', '#walletResult > .card:has(#wIncidents)']],
      assets: ['Assets', ['#walletResult > .two:has(#wBalances)', '#bvCard', '#wPortfolio', '#wPendingCard', '#walletResult > .card:has(#wApprovals)', '#walletResult > .card:has(#wDefi)']],
      counterparties: ['Counterparties', ['#walletResult > .card:has(#wCounterparties)', '#walletResult > .card:has(#wCluster)']],
      behaviour: ['Behaviour', ['#walletResult > .card:has(#wBehaviour)']],
      research: ['Labels and sources', ['#walletResult > .two:has(#wLabels)']]}},
    walletTools: {page: 'wallet', label: 'More wallet tools', before: '#investigateCard', tabs: {
      run: ['Investigate in one run', ['#investigateCard']], compare: ['Compare wallets', ['#compareCard']], p2p: ['Person-to-person trading', ['#p2p-indicatorsCard']]}},
    transaction: {page: 'transaction', label: 'Parts of the transaction result', after: '#txResult > .card:has(#txId)', tabs: {
      overview: ['Overview', ['#txResult > .card:has(#txSummary)', '#txResult > .card:has(#txChecks)', '#txResult > .card:has(#txTransfers)', '#txResult > .card:has(#txParties)', '#txAssistant']],
      effects: ['Effects and calls', ['#txResult > .card:has(#txBal)', '#txResult > .card:has(#txDefi)', '#txResult > .card:has(#txMev)', '#txResult > .card:has(#txExecution)', '#txSmart']],
      contract: ['Contract', ['#txContractCard']], compare: ['Compare', ['#txCompareCard']]}},
    txFind: {page: 'transaction', label: 'Other ways to a transaction', after: '#txResult', move: true, tabs: {
      partial: ['Find by partial details', ['.page > .card:has(#tsForm)']], two: ['Compare two', ['.page > .card:has(#tcForm)']], examples: ['Public examples', ['#incidentExamples', '#txExamples']]}},
    graph: {page: 'graph', label: 'Parts of the trace', before: '#fundflow', tabs: {
      graph: ['Graph', ['#fundflow']], exposure: ['Exposure and summary', ['.page > .two:has(#gExposure)']], destinations: ['Destinations', ['#gLandedCard']],
      transfers: ['Transfers', ['.page > .card:has(#gEdges)']], review: ['Gaps and review', ['.page > .card:has(#gGaps)', '#gReviewCard']]}},
    safe: {page: 'safe', label: 'Parts of the DeFi page', top: true, tabs: {
      multisig: ['Multisig wallets', ['.page > .card:has(#sfForm)', '#dash-safe', '.page > .card:has(#sfWatches)']],
      sign: ['Before you sign', ['#spCard', '.page > .card:has(#sfDecodeForm)']], coins: ['Stablecoins', ['#scCard']],
      protocols: ['Protocols', [], ['utilities', 'protocols']], tokens: ['Tokens', [], ['utilities', 'tokens']], contracts: ['Contracts', [], ['utilities', 'contracts']]}},
    utilities: {page: 'utilities', label: 'Parts of the utilities', top: true, tabs: {
      basics: ['Blocks, calls and links', ['.page > .card:has(#utBlockForm)', '.page > .card:has(#utDecodeForm)', '.page > .card:has(#utLinkForm)', '#historical-balanceCard']],
      protocols: ['Protocols', ['#protocolCard', '#dependenciesCard', '#invariantsCard', '#oracleCard', '#liquidityCard', '#phCard', '#lendingCard', '#stakingCard', '#bridge-reservesCard']],
      tokens: ['Tokens', ['#token-identityCard', '#vestingCard', '#real-world-assetsCard', '#roundCard']],
      contracts: ['Contracts', ['.page > .card:has(#utProxyForm)', '#contract-compareCard', '#simCard']],
      transactions: ['Transactions and incidents', ['#reconstructionCard', '#incidentCard', '#execution-evidenceCard']],
      dao: ['Governance', ['#govCard', '#treasuryCard']]}},
    watchlist: {page: 'watchlist', label: 'Parts of Monitor', top: true, tabs: {
      alerts: ['Alerts', ['#dash-watchlist', '.page > .card:has(#alTable)']], wallets: ['Watched wallets and rules', ['.page > .card:has(#wlForm)', '#monRulesCard', '.page > .card:has(#swBody)']],
      delivery: ['Delivery', ['.page > .card:has(#npForm)', '#acCard']]}},
    screen: {page: 'screen', label: 'Parts of Risk', top: true, tabs: {
      address: ['Addresses', ['.page > .card:has(#scForm)', '#dash-screen', '#sdCard']], transfers: ['Transfers (KYT)', ['.page > .card:has(#scTxForm)', '#stCard']],
      queue: ['Queue and decisions', ['#sqCard', '.page > .card:has(#sdAwaiting)', '#brCard', '#driftCard']], rules: ['Rules and policy', ['#rrCard', '.page > .card:has(#wpForm)']], models: ['Risk models', ['#rmCard', '#rrvCard']]}},
    osint: {page: 'osint', label: 'Parts of OSINT', top: true, tabs: {
      sites: ['Websites', ['.page > .card:has(#osForm)', '#osResult', '#dash-osint', '.page > .card:has(#dwForm)', '#osRegister']], mentions: ['Wallet mentions', ['#osMentions']], companies: ['Companies', ['#epCard', '#edCard']],
      links: ['Links in our records', ['#kgCard']], offers: ['Recovery offers', ['.page > details:has(#osOffer)']], evidence: ['Case evidence', ['#osEvidenceCard']], victims: ['Several victims', [], ['scam', 'victims']]}},
    scam: {page: 'scam', label: 'Parts of OSINT', top: true, tabs: {victims: ['Several victims', ['.page > .card:has(#snForm)']], sites: ['Websites', [], ['osint', 'sites']], companies: ['Companies', [], ['osint', 'companies']], links: ['Links in our records', [], ['osint', 'links']], evidence: ['Case evidence', [], ['osint', 'evidence']]}},
    control: {page: 'control', label: 'Parts of the control centre', before: '#ccmdCard', tabs: {
      overview: ['Overview', ['#ccmdCard', '#ccStats']], usage: ['Usage and security', ['.page > .two:has(#ccUsage)', '.page > .two:has(#ccErrors)']], data: ['Data and backups', ['.page > .two:has(#ccData)', '#erCard', '.page > .card:has(#mbFile)']], limits: ['Limits and capacity', ['.page > .two:has(#ccLimits)', '.page > .card:has(#ccRules)']],
      team: ['Organisation', ['.page > .card:has(#ccWorkload)', '.page > .card:has(#ccThroughput)', '.page > .card:has(#ccStatement)', '.page > .card:has(#ccLead)', '.page > .card:has(#suaList)']],
      plans: ['Plans and modules', ['.page > .card:has(#ccPlans)', '.page > .card:has(#ccFeatures)']], providers: ['Providers', ['.page > .card:has(#pvTable)']], release: ['Release and acceptance', ['#relrCard']]}},
    casesView: {page: 'cases', label: 'Cases', top: true, tabs: {
      list: ['All cases', ['#dash-cases', '#workspaceSearch', '#casesCard > .sectionhead', '#ciPanel', '#ccxPanel', '#caseForm', '#casesCard > .tablewrap']], one: ['Open case', ['#caseDetail']]}},
    case: {page: 'cases', label: 'Parts of the case', after: ['#caseActions', '#caseDetail > .sectionhead'], tabs: {
      notes: ['Notes and evidence', ['#caseDetail > .grid', '#caseDetail > h3:not(.ct)', '#caseDetail > .formrow:has(#evidenceFile)', '#evidenceFiles', role('receipts'), role('exhibits'), role('manifest'), role('redact')]],
      links: ['Links and research', ['#caseDetail > .card:has(#clForm)', '#ccaCard', '#ccrCard', '#cnoCard', '#kitCard', role('entities')]],
      findings: ['Findings and decision', ['#caseDetail > .two:has(#cfForm)', '#caCard', role('hyp'), role('quality')]],
      tasks: ['Tasks', [role('tasks'), role('case-triage'), role('alert-rule'), '#cpbCard', '#cpaCard', '#cqCard', role('time'), role('scope')]],
      loss: ['Loss and recovery', [role('incident'), role('losses'), role('recoveries'), role('client-intake'), role('preservation'), role('authority'), role('counsel'), role('referral-docs'), role('pursuit')]],
      timeline: ['Timeline', ['#caseDetail > h3.ct', '#caseTimelineCard', '#caseEvents', '#caseCustodyCard']],
      report: ['Report', ['#caseReportCard', '#reportSummaryCard', '#cexCard', role('narrative'), role('exports')]],
      people: ['People and sharing', ['#caseMembersPanel > h3', role('list'), role('form'), role('msg'), role('links'), role('clients')]]}}
  };
  const active = {}, counts = {}, labels = {};
  const first = g => Object.keys(GROUPS[g].tabs)[0], current = g => active[g] || first(g);
  const navHtml = (g, on, n = {}) => Object.entries(GROUPS[g].tabs).filter(([k]) => labels[g]?.[k] !== '').map(([k, [name, , go]]) => go ? `<a href="#${go[0]}" data-pt-go="${go.join(':')}">${e(name)} <span aria-hidden="true">→</span></a>` : `<button type="button" data-pt-tab="${k}"${k === on ? ' class="active" aria-current="true"' : ''}>${e(labels[g]?.[k] || name)}${n[k] ? ` <span class="ds-count">${e(n[k])}</span>` : ''}</button>`).join('');
  globalThis.pageTabs = {GROUPS, navHtml, show, reveal, count, label, current};
  if (typeof Element === 'undefined') return;
  function page(g) { return typeof Element === 'undefined' ? null : document.querySelector(`.page[data-page="${GROUPS[g].page}"]`); }

  function anchor(g, root) {
    if (GROUPS[g].top) return root.firstElementChild;
    for (const sel of [GROUPS[g].after || GROUPS[g].before].flat()) { const el = [...root.parentElement.querySelectorAll(sel)].find(x => root.contains(x)); if (el) return el; }
    return null;
  }
  function apply(g) {
    const root = page(g), on = current(g);
    if (!root) return;
    for (const [k, [, wanted]] of Object.entries(GROUPS[g].tabs)) for (const sel of wanted) for (const el of root.parentElement.querySelectorAll(sel)) {
      if (!root.contains(el)) continue;
      if (el.dataset.pt !== `${g}:${k}`) el.dataset.pt = `${g}:${k}`;
      if (el.classList.contains('pt-off') !== (k !== on)) el.classList.toggle('pt-off', k !== on);
    }
    let nav = root.querySelector(`[data-pt-nav="${g}"]`);
    if (!nav) {
      if (!anchor(g, root)) return;
      nav = document.createElement('nav');
      nav.className = 'ds-tabs pt-tabs'; nav.dataset.ptNav = g; nav.setAttribute('aria-label', GROUPS[g].label);
    }
    // Other scripts put their parts into the page later, so the place is checked each time.
    const at = anchor(g, root), before = GROUPS[g].before || GROUPS[g].top;
    if (at && at !== nav && (before ? nav.nextElementSibling !== at : at.nextElementSibling !== nav)) at[before ? 'before' : 'after'](nav);
    if (GROUPS[g].move) for (const [, wanted] of Object.values(GROUPS[g].tabs)) for (const sel of wanted) for (const el of root.parentElement.querySelectorAll(sel))
      if (root.contains(el) && nav.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_PRECEDING) nav.after(el);
    const html = navHtml(g, on, counts[g]);
    nav.classList.toggle('hidden', (html.match(/<button|<a /g) || []).length < 2);
    if (nav.dataset.state !== html) {
      const focused = nav.contains(document.activeElement) && document.activeElement.dataset.ptTab;
      nav.innerHTML = html; nav.dataset.state = html;
      if (focused) nav.querySelector(`[data-pt-tab="${focused}"]`)?.focus({preventScroll: true});
    }
  }
  function show(g, k) { if (!GROUPS[g]?.tabs[k]) return; active[g] = k; apply(g); }
  // Another name for a part; an empty one takes it out of the row, for example "Open case" while no case is open.
  function label(g, k, text) { (labels[g] = labels[g] || {})[k] = text; if (text === '' && current(g) === k) active[g] = first(g); apply(g); }
  function count(g, k, n) { (counts[g] = counts[g] || {})[k] = n || 0; apply(g); }
  function reveal(el) { for (let off = el?.closest?.('.pt-off'); off; off = el.closest('.pt-off')) { const [g, k] = String(off.dataset.pt).split(':'); if (!GROUPS[g]) { off.classList.remove('pt-off'); continue; } show(g, k); } }

  for (const [owner, name] of [[Element, 'scrollIntoView'], [HTMLElement, 'focus']]) {
    const before = owner.prototype[name];
    owner.prototype[name] = function (...args) { reveal(this); return before.apply(this, args); };
  }
  document.addEventListener('DOMContentLoaded', () => {
    // The activity log heading belongs to the timeline, and what stands below the case card belongs to the case.
    const log = document.getElementById('caseEvents')?.previousElementSibling, h = [...document.querySelectorAll('#caseDetail > h3')].find(x => /activity log/i.test(x.textContent));
    (h || log)?.classList.add('ct');
    label('casesView', 'one', '');
    for (const g of Object.keys(GROUPS)) {
      const root = page(g);
      if (!root) continue;
      let waiting = false;
      const later = () => { if (waiting) return; waiting = true; queueMicrotask(() => { waiting = false; apply(g); }); };
      new MutationObserver(later).observe(root, {childList: true, subtree: true});
      apply(g);
    }
    document.addEventListener('click', ev => {
      const b = ev.target.closest('[data-pt-tab]'), go = ev.target.closest('[data-pt-go]');
      if (go) show(...go.dataset.ptGo.split(':'));   // the link itself opens the other page
      if (b) show(b.closest('[data-pt-nav]').dataset.ptNav, b.dataset.ptTab);
    });
  });
})();
