(function () {
  'use strict';
  // Company or project profile (S10.6, S10.15). Every section names its source; nothing here is a score or a finding.
  const e = v => escapeHtml(v == null ? '' : String(v));
  const el = id => document.getElementById(id);
  const num = v => (Number(v) || 0).toLocaleString('en-US');
  const link = (url, text) => /^https?:\/\//.test(String(url || '')) ? `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)}</a>` : e(text);
  const table = (head, rows) => `<div style="overflow-x:auto"><table><tr>${head.map(h => `<th>${e(h)}</th>`).join('')}</tr>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</table></div>`;
  const EMPTY = {unavailable: 'This source did not answer. Try again later; this does not mean there is nothing to find.', disabled: 'This source is switched off.', loading: 'Not loaded yet. The free news service can take up to a minute.'};

  function section(title, sec, body) {
    const content = sec.data ? body(sec.data) : `<p class="hint">${e(EMPTY[sec.status] || sec.status)}</p>` + (sec.open_url ? `<p>${link(sec.open_url, 'Search this name on the official site')}</p>` : '');
    return `<div class="card mt"><h3>${e(title)}</h3>${content}<p class="hint">Source: ${link(sec.url, sec.source)} · ${e(String(sec.retrieved_at || '').slice(0, 16).replace('T', ' '))} UTC</p></div>`;
  }
  const none = text => `<p class="hint">${e(text)}</p>`;

  const registry = d => d.matches.length ? table(['Legal name', 'Status', 'Country', 'Registry number', 'Created', 'LEI'], d.matches.map(m =>
    [e(m.legal_name), e(m.status), e(m.jurisdiction || m.country), e(m.registry_number), e(m.created), link(m.url, m.lei)])) +
    (Number(d.total) > d.matches.length ? none(`${num(d.total)} companies in the register match this name; the first few are shown.`) : '') : none('No company with this name in the register. Many real companies have no LEI.');
  const facts = d => d.matches.length ? table(['Name', 'Description', 'Founded', 'Website'], d.matches.map(m =>
    [link(m.url, m.name || m.id), e(m.description), e(m.founded), link(m.website, m.website || '')])) : none('No organisation with this name.');
  const complaints = d => !d.company ? none('No company with this name in the complaint database. It covers companies serving US consumers.') :
    `<p><b>${num(d.total)}</b> complaints about ${e(d.company)}, <b>${num(d.fraud_or_scam)}</b> of them filed as "Fraud or scam".</p>` +
    table(['Received', 'Issue', 'Product', 'Company response'], d.recent.map(c => [e(c.received), e(c.issue), e(c.sub_product || c.product), e(c.company_response)])) +
    none('Complaints are unverified, and larger companies receive more. The regulator no longer publishes the complaint texts.');
  // Stored counts, shown whether or not the regulator's site answered.
  const cryptoComplaints = d => '<div class="card mt"><h3>US complaints about crypto</h3>' + (d.companies.length ?
      table(['Company', 'Complaints', 'Fraud or scam', 'Last 3 years', 'Latest'], d.companies.map(c => [e(c.company), num(c.total), num(c.issues['Fraud or scam']),
        Object.entries(c.years).slice(-3).map(([y, v]) => `${e(y)}: ${num(v)}`).join(' · '), e(c.last)])) + (d.matched > d.companies.length ? none(`${num(d.matched)} companies match; the largest are shown.`) : '') +
      none('Complaints are unverified, and larger companies receive more.')
      : none('No stored crypto complaint names a company like this. The regulator may use its legal name, for example Winklevoss Exchange for Gemini.')) +
    `<p class="hint">Source: ${link(d.url, 'US CFPB consumer complaint database')} (${e(d.licence)}), stored in AMLPro. Covers ${e(d.covers)}.</p></div>`;
  const secCases = d => '<div class="card mt"><h3>SEC court cases naming this company</h3>' + (d.cases.length ?
      table(['Date', 'Release', 'Company in the release'], d.cases.map(c => [e(c.published), link(c.url, c.number), e(c.companies.join('; '))])) +
      (d.matched > d.cases.length ? none(`${num(d.matched)} releases match; the newest ${d.cases.length} are shown.`) : '') +
      none('The stage is not stored: a release can report a charge, a settlement or a judgment. A different company can have a similar name. A case may later have been settled, dismissed or won by the company: read the release and what followed.')
      : none('No stored release names a company like this. Releases that name only people, or an organisation without Inc, LLC, Ltd or similar, are not in this list.')) +
    `<p class="hint">Source: ${link(d.url, 'SEC litigation releases')}, stored in AMLPro. ${num(d.releases)} releases naming a company, ${e(d.since)} to ${e(d.updated)}.</p></div>`;
  // S10.6: allegation, charge, settlement and conviction are never put in one list.
  const STAGE_ORDER = ['conviction', 'settlement', 'charge', 'allegation', 'cleared', 'unclear'];
  const byStage = (items, stages, row) => STAGE_ORDER.map(k => [k, items.filter(a => (STAGE_ORDER.includes(a.stage) ? a.stage : 'unclear') === k)]).filter(([, list]) => list.length)
    .map(([k, list]) => `<h4 class="mt">${e((stages || {})[k] || 'Unclear: the text does not say which stage was reached. Read the source.')}</h4><ul>${list.map(row).join('')}</ul>`).join('');
  const news = (d, stages, rule) => d.articles.length ? byStage(d.articles, stages, a => `<li>${link(a.url, a.title)} <span class="hint">${e(a.site)} · ${e(a.seen)}${a.language && a.language !== 'English' ? ' · ' + e(a.language) : ''}</span></li>`) +
    none('Links found automatically in the last 3 months. A headline that mentions the name is not a finding against it. ' + (rule || '')) : none('No crime-related news links in the last 3 months.');

  function filings(d, stages) {
    const c = d.company, r = d.releases;
    return (c ? `<p><b>${link(c.url, c.name)}</b>${c.industry ? ' · ' + e(c.industry) : ''}${c.state ? ' · ' + e(c.state) : ''}${c.tickers.length ? ' · ' + c.tickers.map(e).join(', ') : ''}</p>` +
        (c.former_names.length ? `<p>Earlier names: ${c.former_names.map(e).join('; ')}</p>` : '') +
        (c.filings.length ? table(['Filed', 'Form', ''], c.filings.map(f => [e(f.filed), e(f.form), link(f.url, 'Open filing')])) : none('No recent company filings.'))
      : none(d.company_failed ? 'The company filings did not load. Try again later.' : d.company_known ? 'The recorded SEC number has no company page.' : 'No SEC number is recorded for this name. Most companies outside US markets have none.')) +
      '<h4>Court-action releases</h4>' + (!r ? none('The release list did not load. Try again later.') : r.matches.length ? byStage(r.matches, stages, m => `<li>${link(m.url, m.number)} <span class="hint">${e(m.published)}</span></li>`) +
        none('These releases mention the name. The organisation may be the defendant, a victim or only mentioned: read the release.')
        : none(`None of the ${num(r.checked)} most recent releases mentions this name. Older releases are not covered here.`)) + `<p>${link(d.releases_url, 'All SEC litigation releases')}</p>`;
  }

  function own(d) {
    const p = d.phishing_domains;
    return '<div class="card mt"><h3>AMLPro records</h3>' +
      (d.sanctions.length ? `<div class="ind on">⚠ Sanctions list entries with this name: ${d.sanctions.map(s => `${e(s.name)} (${e(s.source)}, ${num(s.wallets)} wallets)`).join('; ')}</div>` : none('No sanctioned organisation with wallets under this name.')) +
      (d.sanctions_type_not_recorded ? `<div class="ind on">⚠ ${num(d.sanctions_type_not_recorded)} more sanctioned wallets match this name, but the list does not say whether the entry is an organisation or a person. Check the official list.</div>` : '') +
      (d.wallets.length ? table(['Network', 'Category', 'Wallets', 'Evidence level', 'Source'], d.wallets.map(w => [e(w.network), e(w.category), num(w.wallets), e(w.classification), e(w.source)])) +
        none('Counts only. To see a wallet, search its exact address.') : none('No attributed wallets under this name.')) +
      (p.count ? `<div class="ind on">⚠ ${num(p.count)} reported phishing domains contain this name, for example ${p.examples.slice(0, 5).map(e).join(', ')}</div><p class="hint">${e(p.note)} List date ${e(p.list_date)}.</p>` : '') + '</div>';
  }

  const newsHtml = (sec, r) => section('Crime-related news', sec, d => news(d, r && r.stages, r && r.stage_rule));
  // The profile is shown first; the news links follow when their slow source answers.
  async function loadNews(r) {
    let found;
    try { found = await api('/api/v1/osint/entity-profile/news?q=' + encodeURIComponent(r.name)); }
    catch (err) { found = {...r.news, status: 'unavailable'}; }
    r.news = found;                                   // a later "Save to case" includes it
    if (shown === r && el('epNews')) el('epNews').innerHTML = newsHtml(found, r);
  }
  let shown = null;

  function profileHtml(r) {
    return `<h2>${e(r.name)}</h2>` + (r.connections.length ? '<div class="card mt"><h3>Links between sources</h3>' +
      r.connections.map(c => `<p><span class="badge ${c.kind === 'same_lei' || c.kind === 'same_cik' || c.kind === 'known_name' ? 'b-ok' : 'b-warn'}">${e(c.confidence)} confidence</span> ${e(c.text)}${c.url ? ' ' + link(c.url, 'Open source') : ''}</p>`).join('') + '</div>' : '') +
      own(r.amlpro) + section('Company register', r.registry, registry) + section('Public facts', r.facts, facts) +
      section('US regulator (SEC)', r.filings, d => filings(d, r.stages)) + secCases(r.sec_cases) + section('US consumer complaints', r.complaints, complaints) + cryptoComplaints(r.crypto_complaints) + '<div id="epNews">' + newsHtml(r.news, r) + `</div><p class="hint mt">${e(r.note)}</p>`;
  }

  // Plain-text record of one search for a case. The full answer is not stored anywhere else.
  function evidenceBody(r) {
    const state = s => s.data ? null : (EMPTY[s.status] || s.status);
    const lines = [`Company profile search for "${r.name}" at ${r.retrieved_at}.`];
    lines.push('Company register: ' + (state(r.registry) || r.registry.data.matches.map(m => `${m.legal_name} (LEI ${m.lei}, ${m.jurisdiction || m.country}, ${m.status})`).join('; ') || 'no match'));
    lines.push('Public facts: ' + (state(r.facts) || r.facts.data.matches.map(m => `${m.name} (${m.url})`).join('; ') || 'no match'));
    lines.push('US consumer complaints: ' + (state(r.complaints) || (r.complaints.data.company ? `${r.complaints.data.company}: ${r.complaints.data.total} total, ${r.complaints.data.fraud_or_scam} filed as fraud or scam` : 'no match')));
    const cc = r.crypto_complaints;
    lines.push(`US complaints about crypto (stored, ${cc.updated}): ` + (cc.companies.map(c => `${c.company}: ${c.total}, ${c.issues['Fraud or scam'] || 0} filed as fraud or scam`).join('; ') || 'no match'));
    const s = r.filings.data;
    lines.push('US SEC: ' + (state(r.filings) || (s.company ? `${s.company.name} (CIK ${s.company.cik}, ${s.company.url})` : s.company_failed ? 'company filings did not load' : 'no SEC company recorded') + '; ' +
      (s.releases ? (s.releases.matches.map(m => `${m.stage ? `[${m.stage}] ` : ''}${m.number} ${m.published || ''} ${m.url}`).join(', ') || `no mention in the ${s.releases.checked} most recent court-action releases`) : 'release list did not load')));
    lines.push(`SEC court cases naming the company (stored, ${r.sec_cases.updated}): ` + (r.sec_cases.cases.map(c => `${c.number} ${c.published} ${c.companies.join('; ')} ${c.url}`).join(', ') || 'no match'));
    lines.push('News links: ' + (state(r.news) || r.news.data.articles.map(a => `[${a.stage || 'unclear'}] ${a.title} (${a.url}, ${a.seen})`).join('; ') || 'none'));
    const p = r.amlpro.phishing_domains;
    lines.push(`AMLPro records: ${r.amlpro.sanctions.length} sanctions entries; ${r.amlpro.wallets.map(w => `${w.wallets} ${w.category} wallets on ${w.network} (${w.source})`).join('; ') || 'no attributed wallets'}; ${p.count} reported phishing domains contain the name.`);
    r.connections.forEach(c => lines.push(`Link (${c.confidence} confidence): ${c.text}`));
    return {evidence_type: 'company_profile', label: `Company profile: ${r.name}`.slice(0, 180), source: 'GLEIF, Wikidata, US SEC, US CFPB, GDELT, AMLPro records',
      captured_at: r.retrieved_at, description: lines.join('\n').slice(0, 5000), limitations: String(r.note).slice(0, 3000)};
  }
  async function offerSave(r) {
    const cases = await api('/api/v1/cases').then(d => Array.isArray(d) ? d : d.items || []).catch(() => null);
    if (!cases) return el('epOut').insertAdjacentHTML('beforeend', '<p class="hint" role="status">Your cases could not be loaded, so this profile cannot be saved to one yet. Look up the name again to retry.</p>');
    if (!cases.length) return;
    el('epOut').insertAdjacentHTML('beforeend', `<form id="epSave" class="formrow mt"><select class="field" id="epCase" aria-label="Case">${cases.slice(0, 200).map(c => `<option value="${e(c.id)}">${e(c.title)}</option>`).join('')}</select><button class="btn secondary" type="submit">Save to case</button><span class="hint" id="epSaved" role="status"></span></form>`);
    el('epSave').addEventListener('submit', async ev => {
      ev.preventDefault();
      const b = ev.target.querySelector('button'); b.disabled = true;
      try { await api('/api/v1/cases/' + encodeURIComponent(el('epCase').value) + '/evidence', {method: 'POST', body: JSON.stringify(evidenceBody(r))}); el('epSaved').textContent = 'Saved as evidence.'; }
      catch (err) { el('epSaved').textContent = err.message; b.disabled = false; }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const form = el('epForm');
    if (!form) return;
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const m = el('epMsg'), b = el('epGo');
      b.disabled = true; b.textContent = 'Searching…'; m.className = 'message hidden'; el('epOut').innerHTML = '';
      try { const r = await api('/api/v1/osint/entity-profile?q=' + encodeURIComponent(el('epName').value.trim())); shown = r; el('epOut').innerHTML = profileHtml(r); offerSave(r); if (r.news.status === 'loading') loadNews(r); }
      catch (err) { m.textContent = err.message; m.className = 'message error'; }
      finally { b.disabled = false; b.textContent = 'Search'; }
    });
  });
  globalThis.entityProfileUx = {profileHtml, evidenceBody, loadNews};
}());
