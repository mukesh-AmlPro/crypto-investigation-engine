// AMLPro: "Your modules" card on the Overview. The roadmap and product pages talk about modules (Explorer, DeFi,
// Monitor, Risk, Cases…); the dashboard menu is organised by task. This card shows where each module lives.
'use strict';
const AMLPRO_MODULES = [
  {id: 'S3', name: 'Trace', what: 'Follow the money', pages: [['flow', 'Fund flow canvas'], ['graph', 'Auto trace'], ['crosschain', 'Cross-chain']]},
  {id: 'S4', name: 'Explorer', what: 'One transaction in depth', pages: [['transaction', 'Transaction'], ['wallet', 'Wallet intelligence'], ['history', 'History download']]},
  {id: 'S5', name: 'DeFi', what: 'Swaps, pools, mixers, Safe', pages: [['transaction', 'Transaction → Decode DeFi'], ['safe', 'Safe monitor']]},
  {id: 'S6', name: 'Monitor', what: 'Watch addresses, get alerts', pages: [['watchlist', 'Watchlist and alerts']]},
  {id: 'S7', name: 'Risk', what: 'Sanctions and risk', pages: [['screen', 'Screening'], ['sanctions', 'Sanctions data'], ['labels', 'Address labels']]},
  {id: 'S8', name: 'Cases', what: 'Cases, evidence, reports', pages: [['cases', 'Cases'], ['investigations', 'Saved investigations'], ['customers', 'Customers']]},
  {id: 'S9', name: 'Assistant', what: 'Leads and case summary', pages: [['wallet', 'Wallet → Assistant'], ['cases', 'Case → AI summary']]},
  {id: 'S10', name: 'OSINT', what: 'Websites and wallet mentions', pages: [['osint', 'OSINT: public sources'], ['scam', 'Scam network']]},
];
(function () {
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s)) : String(s));
  function html() {
    return '<div class="sectionhead"><div><h2>Your AMLPro modules</h2><small>Where each module from the roadmap lives in this dashboard</small></div></div>' +
      '<div class="modmap">' + AMLPRO_MODULES.map(m => `<div class="modtile"><b>${esc(m.name)}</b> <span class="hint">${esc(m.id)}</span>` +
        `<div class="hint">${esc(m.what)}</div><div class="modlinks">` +
        m.pages.map(([page, label]) => `<a class="link" href="#${esc(page)}">${esc(label)}</a>`).join('') + '</div></div>').join('') + '</div>';
  }
  document.addEventListener('DOMContentLoaded', () => {
    const sec = document.querySelector('section.page[data-page="overview"]');
    if (!sec || document.getElementById('modMap')) return;
    const card = document.createElement('div');
    card.className = 'card'; card.id = 'modMap'; card.style.marginBottom = '14px';
    card.innerHTML = html();
    sec.prepend(card);
  });
  globalThis.amlproModules = {list: AMLPRO_MODULES, html};
}());
