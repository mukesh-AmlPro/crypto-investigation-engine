// AMLPro S7.22.02 and S7.22.05: exchange and protocol directory and dated regulatory references, from lists that ship with AMLPro.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const link = (url, text) => /^https:\/\//.test(String(url || '')) ? `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)}</a>` : e(text);
  const many = (n, one, more) => `${e(Number(n).toLocaleString('en-US'))} ${n === 1 ? one : more}`;
  const net = n => e(typeof netName === 'function' ? netName(n) : n);
  const sourceLine = s => `${link(s.url, s.name)}<br><span class="hint">${e(s.date_means)} ${e(s.date)}${s.licence ? ', ' + e(s.licence) : ''}</span>`;
  const sourcesHtml = list => list.slice(0, 2).map(sourceLine).join('<br>') + (list.length > 2 ? `<details><summary>${many(list.length - 2, 'more source', 'more sources')}</summary>${list.slice(2).map(sourceLine).join('<br>')}</details>` : '');
  function directoryHtml(d) {
    if (!d.items.length) return `<p>No name in the bundled lists fits. That says nothing about the name.</p><p class="hint">${e(d.note)}</p>`;
    return `<p>${e(d.matched)} of ${e(d.total)} names${d.matched > d.items.length ? `, the first ${e(d.items.length)} shown` : ''}.</p><div class="tablewrap">${table(['Name', 'Kind', 'In the lists', 'Source and date', 'Official texts', 'Licence'], d.items.map(i => [
      `<b>${e(i.name)}</b>` + (i.legal ? `<br><span class="hint">${e(i.legal.names.join('; '))} (${e(i.legal.relation)})</span>` : '') + `<br><button class="link" type="button" data-directory-profile="${e(i.name)}">Company profile</button>`,
      e(i.kind_name), i.wallet_count ? `${many(i.wallet_count, 'wallet', 'wallets')}<br><span class="hint">${i.networks.map(net).join(', ')}</span>` : '<span class="hint">no wallet</span>',
      sourcesHtml(i.sources),
      i.court_release_count === null ? '<span class="hint">not looked up: no source states the legal name</span>' : (i.court_releases.map(c => `${link(c.url, c.number)} ${e(c.date)}<br><span class="hint">${e(c.stage)}</span>`).join('<br>') || '<span class="hint">no stored SEC release</span>') +
        `<br>${many(i.complaint_count, 'US complaint', 'US complaints')} <span class="hint">(unverified, ${link(i.complaints_url, 'CFPB')}, ${e(i.complaints_updated)})</span>`,
      `<span title="${e(i.licence_note)}">${e(i.licence_status)}</span>`]))}</div><p class="hint">${e(d.note)} Licence: ${e(d.items[0].licence_note)}</p>`;
  }
  function referencesHtml(d) {
    const s = d.sec, l = d.sec_list;
    return (d.items.length ? `<div class="tablewrap">${table(['Date', 'Text', 'What it is', 'Wallets in it'], d.items.map(i => [i.date ? e(i.date) : '<span class="hint">date not recorded</span>', `${link(i.url, i.title)}<br><span class="hint">${e(i.authority)}</span>`, e(i.stage), `${e(i.wallet_count)} <span class="hint">(${i.networks.map(net).join(', ')}), checked ${e(i.checked)}</span>`]))}</div>` : '<p>No bundled filing or FBI text has this word in its title.</p>') +
      `<h4 class="mt">US SEC court releases</h4>` + (!s ? '<p class="hint">Enter a company name to search them.</p>' : s.cases.length ? `<p class="hint">${e(s.warning)}</p><div class="tablewrap">${table(['Date', 'Release', 'Company in the release', 'Stage'], s.cases.map(c => [e(c.published), link(c.url, c.number), e(c.companies.join('; ')), e(c.stage)]))}</div>` + (s.matched > s.cases.length ? `<p class="hint">${e(s.matched)} fit; the newest ${e(s.cases.length)} are shown.</p>` : '') : '<p>No stored release names a company like this.</p>') +
      `<p class="hint">${link(l.url, 'SEC litigation releases')} (${e(l.licence)}), ${many(l.releases, 'release', 'releases')} that name a company, ${e(l.since)} to ${e(l.updated)}. ${e(d.note)}</p>`;
  }
  globalThis.directoryUi = {directoryHtml, referencesHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const profile = $('epCard');
    if (!profile) return;
    profile.insertAdjacentHTML('afterend', '<div class="card mt" id="edCard"><div class="sectionhead"><div><h2>Exchange and protocol directory</h2><small>Names in the lists that ship with AMLPro, each with source and date</small></div></div>' +
      '<form id="edForm" class="formrow"><input class="field" id="edWord" maxlength="80" placeholder="Name, or empty for all" aria-label="Name" style="flex:1;min-width:200px"><select class="field" id="edKind" aria-label="Kind"><option value="">All kinds</option><option value="exchange">Exchanges</option><option value="defi">DeFi protocols</option><option value="bridge">Bridges</option><option value="mixer">Mixers</option><option value="mining_pool">Mining pools</option><option value="company">Companies behind a brand</option></select>' +
      '<button class="btn" type="submit">Show directory</button><button class="btn secondary" type="button" id="edRefs">Show regulatory references</button></form><div id="edOut" class="mt" aria-live="polite"></div></div>');
    let ticket = 0;
    async function load(references) {
      const mine = ++ticket, q = encodeURIComponent($('edWord').value.trim());
      let html;
      try { html = references ? referencesHtml(await api('/api/v1/intel/regulatory-references?q=' + q)) : directoryHtml(await api(`/api/v1/intel/directory?q=${q}&kind=${encodeURIComponent($('edKind').value)}`)); }
      catch (err) { html = `<div class="message error">Not loaded, so nothing is known from these lists. ${e(err.message)}</div>`; }
      if (mine === ticket) $('edOut').innerHTML = html;
    }
    $('edForm').addEventListener('submit', ev => { ev.preventDefault(); load(false); });
    $('edRefs').addEventListener('click', () => load(true));
    $('edOut').addEventListener('click', ev => {   // fills the form only: a profile search counts against the hourly limit
      const b = ev.target.closest('[data-directory-profile]');
      if (b) { $('epName').value = b.dataset.directoryProfile; profile.scrollIntoView({block: 'start'}); $('epGo').focus(); }
    });
    // S12.17.03: the parts of the KYT page, reachable from its top
    const parts = [['scForm', 'Address'], ['scTxHash', 'Transaction'], ['stForm', 'Deposit or withdrawal'], ['sqCard', 'Queue'], ['rrList', 'Risk rules'], ['wpForm', 'Review policy']].filter(([id]) => $(id));
    const screen = document.querySelector('.page[data-page="screen"]');
    if (screen) {
      screen.insertAdjacentHTML('afterbegin', `<nav class="formrow" id="kytParts" aria-label="Parts of KYT" style="margin-bottom:12px"><b>KYT</b>${parts.map(([id, label]) => `<button class="btn secondary sm" type="button" data-kyt-part="${id}">${label}</button>`).join('')}</nav>`);
      $('kytParts').addEventListener('click', ev => {
        const b = ev.target.closest('[data-kyt-part]');
        if (!b) return;
        const card = $(b.dataset.kytPart).closest('.card') || $(b.dataset.kytPart), first = card.querySelector('input:not([type=checkbox]),select,textarea,button');
        card.scrollIntoView({block: 'start'});
        first?.focus({preventScroll: true});
      });
    }
  });
})();
