// AMLPro S12.13.01, S12.13.02: one wallet or transaction carried between Explorer, Trace, Risk, Monitor and Cases, with what is already recorded about it.
// A step only fills the form of the next page. It never starts a search, because searches count against the plan.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const TX = /^(0x)?[0-9a-fA-F]{64}$/;
  // page: the fields that hold a subject there. The first filled pair wins.
  const READ = {
    wallet: [['wallet', 'walletNetwork', 'walletAddress']], transaction: [['transaction', 'txNetwork', 'txHash']], graph: [['wallet', 'trNetwork', 'trSeed']], flow: [['auto', 'fcNet', 'fcAddr']],
    screen: [['transaction', 'scTxNet', 'scTxHash'], ['wallet', 'scNet', 'scAddrs']], watchlist: [['wallet', 'wlNetwork', 'wlAddress']], cases: [['wallet', 'caseNetwork', 'caseAddress']]
  };
  const STEPS = {
    wallet: [['Explorer', 'wallet', {walletNetwork: 'network', walletAddress: 'ref'}], ['Trace', 'graph', {trNetwork: 'network', trSeed: 'ref'}], ['Risk', 'screen', {scNet: 'network', scAddrs: 'ref', scTxHash: ''}],
      ['Monitor', 'watchlist', {wlNetwork: 'network', wlAddress: 'ref'}], ['Cases', 'cases', {caseNetwork: 'network', caseAddress: 'ref', caseTitle: 'title'}]],
    transaction: [['Explorer', 'transaction', {txNetwork: 'network', txHash: 'ref'}], ['Trace', 'flow', {fcNet: 'network', fcAddr: 'ref'}], ['Risk', 'screen', {scTxNet: 'network', scTxHash: 'ref', scAddrs: ''}],
      ['Monitor', null, 'A transaction cannot be watched. Open it in Explorer and watch one of its wallets.'], ['Cases', 'cases', {caseNetwork: 'network', caseTitle: 'title', caseDescription: 'about', caseAddress: ''}]]
  };
  const titleOf = s => `${s.kind === 'wallet' ? 'Wallet' : 'Transaction'} ${s.ref.slice(0, 10)}…${s.ref.slice(-6)}`;
  function read(page, value) {
    for (const [kind, net, ref] of READ[page] || []) {
      const network = String(value(net) || '').trim(), text = String(value(ref) || '').trim().split(/\s+/)[0];
      if (network && text) return {kind: kind === 'auto' ? (TX.test(text) ? 'transaction' : 'wallet') : kind, network, ref: text};
    }
    return null;
  }
  function plan(subject, label) {
    const step = (STEPS[subject.kind] || []).find(s => s[0] === label);
    if (!step || !step[1]) return null;
    const from = {network: subject.network, ref: subject.ref, title: titleOf(subject), about: `Transaction hash: ${subject.ref}`};
    return {page: step[1], fields: Object.fromEntries(Object.entries(step[2]).map(([id, what]) => [id, what ? from[what] : '']))};
  }
  const many = (n, one, more) => `${e(n)} ${n === 1 ? one : more}`;
  function barHtml(subject, page, d, error) {
    const known = [];
    if (d) {
      if (d.alerts.open) known.push(`<a class="link" href="#watchlist"><b>${many(d.alerts.open, 'open alert', 'open alerts')}</b></a>: ${e(d.alerts.items[0].title)}`);
      if (d.screening) known.push(`Your last screening, ${e(String(d.screening.created_at).slice(0, 10))}: <b>${e(d.screening.status)}</b>${d.screening.complete ? '' : ' (not complete)'}`);
      if (d.watched_since) known.push(`Watched since ${e(String(d.watched_since).slice(0, 10))}`);
      known.push(...d.cases.items.map(c => `Case <button class="link" type="button" data-handoff-case="${e(c.id)}">${e(c.title)}</button> (${e(c.status.replace(/_/g, ' '))})`));
      if (d.cases.count > d.cases.items.length) known.push(`${e(d.cases.count - d.cases.items.length)} more cases`);
      if (d.saved_investigations) known.push(`<a class="link" href="#investigations">${many(d.saved_investigations, 'saved investigation', 'saved investigations')}</a>`);
      if (!known.length) known.push('Nothing recorded by you yet');
    }
    return `<div class="formrow"><b>${subject.kind === 'wallet' ? 'Wallet' : 'Transaction'}</b> <span class="mono" style="overflow-wrap:anywhere">${e(subject.ref)}</span> <span class="hint">${e(subject.network)}</span></div>` +
      `<nav class="formrow mt" aria-label="Take this ${subject.kind} to another page">${STEPS[subject.kind].map(([label, to, why]) => to ? `<button class="btn secondary sm" type="button" data-handoff="${label}"${to === page ? ' aria-current="page" disabled' : ''}>${label}</button>` : `<button class="btn secondary sm" type="button" disabled title="${e(why)}">${label}</button>`).join('')}</nav>` +
      (error ? `<p class="hint">What you already have on it could not be loaded, so it is unknown. ${e(error)}</p>` : d ? `<p class="hint">${known.join(' · ')}. ${e(d.note)}</p>` : '');
  }
  globalThis.handoffUi = {read, plan, barHtml, READ, STEPS};

  document.addEventListener('DOMContentLoaded', () => {
    const first = document.querySelector('.page');
    if (!first || !document.getElementById('walletForm')) return;
    first.insertAdjacentHTML('beforebegin', '<section class="card hidden" id="handoffBar" aria-label="Current wallet or transaction" style="margin-bottom:16px"></section>');
    const bar = $('handoffBar');
    let subject = null, ticket = 0, timer = null, shown = '';
    const page = () => (location.hash || '#overview').slice(1);
    // Below the form that holds the wallet: above it, the whole page moved down while somebody was still typing.
    function stand(here) {
      const field = here !== 'cases' && (READ[here] || []).map(r => $(r[2])).find(el => el && el.value.trim()), card = field && field.closest('.page > *');
      if (card) card.after(bar); else first.before(bar);
      bar.classList.toggle('mt', !!card);
    }
    const known = net => typeof NET_BY !== 'undefined' && !!NET_BY[net];
    async function show(s) {
      const mine = ++ticket, here = page();
      subject = s && READ[here] && known(s.network) ? s : null;
      const key = subject ? [here, subject.kind, subject.network, subject.ref].join('|') : '';
      if (key && key === shown) return;
      shown = key;
      if (!subject) { bar.classList.add('hidden'); bar.innerHTML = ''; return; }
      let d = null, error = '', refused = false;
      const answer = api(`/api/v1/intel/subject/${encodeURIComponent(s.network)}/${s.kind}/${encodeURIComponent(s.ref)}`).then(x => { d = x; }, err => { refused = err.status === 422; error = err.message; });
      // A short wait first: an address that the server refuses must not open the bar for a moment and close it again.
      if (bar.classList.contains('hidden')) await Promise.race([answer, new Promise(done => setTimeout(done, 500))]);
      if (mine !== ticket) return;
      if (!refused) { stand(here); bar.innerHTML = barHtml(subject, here, d, error); bar.classList.remove('hidden'); }
      await answer;
      if (mine !== ticket) return;
      if (refused) show(null); else bar.innerHTML = barHtml(s, here, d, error);
    }
    const refresh = () => { clearTimeout(timer); timer = setTimeout(() => show(read(page(), id => $(id) && $(id).value)), 350); };
    function go(s, label) {
      const p = plan(s, label);
      if (!p) return;
      for (const [id, value] of Object.entries(p.fields)) {
        const el = $(id);
        if (!el) continue;
        if (el.tagName === 'SELECT' && !el.options.length) fillNetworkSelect(id, false);   // some pages fill their list only at the first visit
        el.value = value;
        if (el.value !== value) { notify(`${label} does not offer the network ${s.network}. Nothing was handed over.`, 'error'); return; }   // never another network in silence
      }
      globalThis.pageTabs?.reveal(Object.entries(p.fields).filter(([, v]) => v === s.ref).map(([id]) => $(id)).find(Boolean));   // the part that holds the filled form
      shown = '';
      if (page() === p.page) show(s); else { subject = s; location.hash = '#' + p.page; }
    }
    globalThis.handoffUi.go = go;
    document.addEventListener('click', ev => {
      const step = ev.target.closest('[data-handoff]'), open = ev.target.closest('[data-handoff-case]'), pick = ev.target.closest('[data-handoff-pick]');
      if (step && subject) go(subject, step.dataset.handoff);
      if (open) { location.hash = '#cases'; openCase(open.dataset.handoffCase); }
      if (pick) { show({kind: pick.dataset.kind, network: pick.dataset.net, ref: pick.dataset.handoffPick}); bar.scrollIntoView({block: 'nearest'}); }
    });
    document.addEventListener('input', ev => { if (ev.target.closest('form') && (READ[page()] || []).some(r => r.includes(ev.target.id))) refresh(); });
    window.addEventListener('hashchange', refresh);
    const beforeCase = openCase;
    openCase = async function (id) {
      const out = await beforeCase(id);
      try {
        const c = await api('/api/v1/cases/' + encodeURIComponent(id));
        const net = typeof NETS !== 'undefined' && NETS.find(n => [n.id, n.name, n.symbol].some(x => String(x || '').toLowerCase() === String(c.network || '').toLowerCase()));
        if (selectedCaseId === id && page() === 'cases') show(c.subject_address && net ? {kind: 'wallet', network: net.id, ref: c.subject_address} : null);
      } catch { /* the case itself has shown the error */ }
      return out;
    };
    for (const name of ['investigateWallet', 'investigateTx']) {   // these fill the forms without an input event
      const before = name === 'investigateWallet' ? investigateWallet : investigateTx;
      const after = async function (...args) { const out = await before(...args); shown = ''; refresh(); return out; };
      if (name === 'investigateWallet') investigateWallet = after; else investigateTx = after;
    }
  });
})();
