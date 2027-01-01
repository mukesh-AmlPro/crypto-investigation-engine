// S10.8.02. Only the selected network, address and local record reference cross the API boundary.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const year = r => r.published_on ? r.published_on.slice(0, 4) : 'Unknown';
  const citation = r => ({evidence_type: 'osint wallet mention', label: 'Wallet mention', reference: r.reference});
  const match = r => r.match === 'exact' ? 'Exact network and address' : 'Ambiguous · source does not state a network';
  function sourceLink(url, label) {
    try {
      const u = new URL(url);
      if (u.protocol !== 'https:' || u.username || u.password || u.search || u.hash) return '';
      return `<a href="${e(u.href)}" rel="noopener noreferrer" target="_blank">${e(label)} (${e(u.hostname)})</a>`;
    } catch { return ''; }
  }
  function card(r, index) {
    const sources = r.urls.map((url, i) => sourceLink(url, i ? 'Mirror' : 'Open original')).filter(Boolean);
    const fields = [
      ['Source ID', r.source_id], ['Version', r.version], ['Last checked', r.checked_on || 'Unknown'],
      ['Review', r.review], ['Source confidence', r.reliability], ['Licence', r.licence], ['Record SHA-256', r.sha256]
    ];
    return `<article data-wm-row="${index}"><div class="hint">${e(r.source_class)} · ${r.published_on ? `Published ${e(r.published_on)}` : 'Publication date unknown'}</div>
      <h3>${e(r.title)}</h3><b>${match(r)}</b>
      <p><span class="mono">${e(r.address)}</span> · ${e(r.network || 'Network unstated')}</p>
      <p>${e(r.label)}${r.locator ? `<br>${e(r.locator)}` : ''}</p>
      <p class="hint">${e(r.scope)}${r.copies > 1 ? ` Grouped ${e(r.copies)} records from one origin.` : ''}</p>
      <details><summary>Evidence and source details</summary><dl>${fields.map(([k, v]) => `<dt>${k}</dt><dd>${e(v)}</dd>`).join('')}</dl></details>
      <div class="formrow">${sources.join(' ') || 'Source link unavailable'}<button type="button" class="btn secondary sm" data-wm-cite aria-expanded="false" aria-controls="wmCase${index}">Add to case</button></div>
      <div class="formrow mt" id="wmCase${index}" role="status"></div></article>`;
  }
  function listHtml(items, kind, date, chain) {
    const html = items.map((r, i) => (!kind || r.source_class === kind) && (!date || year(r) === date) &&
      (!chain || r.match === chain) ? card(r, i) : '').filter(Boolean);
    return `<div class="hint mt" role="status">${html.length ? `Showing ${html.length} of ${items.length} ${items.length === 1 ? 'record' : 'records'}` : 'No records match these filters. Clear a filter to see more.'}</div>` + html.join('');
  }
  function resultHtml(d) {
    const c = d.coverage, items = d.items;
    const gaps = [['Searched', c.searched], ['Unavailable', c.unavailable], ['Disabled', c.disabled]]
      .filter(([, keys]) => keys.length).map(([label, keys]) => `<p><b>${label}</b> ${e(keys.join(', '))}</p>`).join('');
    const coverage = `<p><b>${e(d.network)}</b> · <span class="mono">${e(d.address)}</span></p>
      <p class="hint">${e(d.note)}</p><details><summary>Coverage and retrieval time</summary>${gaps}<p>Read from local snapshots at ${e(d.retrieved_at)}</p></details>`;
    if (!items.length) return coverage;
    const options = values => [...new Set(values)].sort().map(x => `<option value="${e(x)}">${e(x)}</option>`).join('');
    return coverage + `<div class="formrow mt" id="wmFilters">
      <label>Source class<select class="field" id="wmClass"><option value="">All sources</option>${options(items.map(r => r.source_class))}</select></label>
      <label>Publication year<select class="field" id="wmYear"><option value="">All years</option>${options(items.map(year))}</select></label>
      <label>Match<select class="field" id="wmMatch"><option value="">All matches</option><option value="exact">Exact only</option><option value="ambiguous">Ambiguous only</option></select></label></div>
      <div id="wmList">${listHtml(items)}</div>`;
  }
  function summary(d) {
    if (d.status === 'unavailable') return 'No sources were available. Search again later.';
    const n = d.exact_origins;
    const found = n ? `Exact match in ${n} ${n === 1 ? 'original source' : 'original sources'}.` :
      d.items.length ? 'Only ambiguous mentions found.' : 'No match in the sources searched.';
    return `${found} ${d.coverage.sources} local ${d.coverage.sources === 1 ? 'source' : 'sources'} searched.${d.status === 'partial' ? ' Coverage is partial.' : ''}`;
  }
  globalThis.walletMentionsUx = {summary, resultHtml, listHtml, citation, sourceLink};
  if (typeof document === 'undefined') return;

  document.addEventListener('DOMContentLoaded', () => {
    const form = el('wmForm'), network = el('wmNetwork'), address = el('wmAddress'), results = el('wmResult');
    if (!form) return;
    let generation = 0, result = null, owner = null;
    const saved = new Set(), saving = new Set();
    function clear() {
      ++generation;
      result = owner = null;
      results.replaceChildren();
      el('wmStatus').textContent = '';
      el('wmSubmit').disabled = false;
      saved.clear();
      saving.clear();
    }
    function networks() {
      const selected = network.value;
      network.replaceChildren(new Option('Choose a network', ''));
      for (const n of NETS) network.add(new Option(n.name, n.id));
      network.value = selected;
      if (selected !== network.value) clear();
    }
    networks();
    window.addEventListener('amlpro:networks-ready', networks);
    document.addEventListener('amlpro:workspace-hidden', () => { clear(); form.reset(); });
    window.addEventListener('hashchange', () => { if (location.hash.split('/')[0] !== '#osint') clear(); });
    form.addEventListener('input', clear);
    network.addEventListener('change', clear);
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      clear();
      const seq = generation, query = {network: network.value, address: address.value.trim()};
      owner = signedInUser;
      const active = () => seq === generation && owner && owner === signedInUser &&
        network.value === query.network && address.value.trim() === query.address;
      el('wmSubmit').disabled = true;
      el('wmStatus').textContent = 'Searching local sources…';
      try {
        const d = await api('/api/v1/osint/wallet-mentions', {method: 'POST', body: JSON.stringify(query)});
        if (!active()) return;
        results.innerHTML = resultHtml(d);
        result = d;
        el('wmStatus').textContent = summary(d);
      } catch (err) {
        if (active()) el('wmStatus').textContent = err.message || 'Search failed. Try again.';
      } finally { if (seq === generation) el('wmSubmit').disabled = false; }
    });
    results.addEventListener('change', ev => {
      if (!result || !ev.target.closest('#wmFilters')) return;
      el('wmList').innerHTML = listHtml(result.items, el('wmClass').value, el('wmYear').value, el('wmMatch').value);
    });
    results.addEventListener('click', async ev => {
      const article = ev.target.closest('[data-wm-row]'), button = ev.target.closest('button');
      if (!owner || owner !== signedInUser || !result || !article || !button || button.disabled) return;
      const row = result.items[Number(article.dataset.wmRow)], box = article.querySelector('[role="status"]');
      const seq = generation, current = () => generation === seq && owner === signedInUser && box.isConnected;
      if (button.hasAttribute('data-wm-cite')) {
        if (button.getAttribute('aria-expanded') === 'true') {
          box.replaceChildren();
          button.setAttribute('aria-expanded', 'false');
          return;
        }
        button.disabled = true;
        box.textContent = 'Loading open cases…';
        try {
          const data = await api('/api/v1/cases?limit=100');
          if (!current()) return;
          const open = data.items.filter(c => c.status !== 'closed');
          const chosen = typeof selectedCaseId === 'undefined' ? '' : selectedCaseId;
          const options = globalThis.osintEvidence.optionsHtml(open, chosen, 'Choose a case');
          box.innerHTML = (open.length ? `<label>Open case<select class="field">${options}</select></label>
            <button type="button" class="btn sm" data-wm-save>Add evidence</button>` : 'No open case in this list. Create one under Cases.') +
            '<div class="hint">Showing open cases from the first 100 accessible cases. Citations start as unverified.</div><span role="status"></span>';
          button.setAttribute('aria-expanded', 'true');
          box.querySelector('select')?.focus();
        } catch (err) { if (current()) box.textContent = err.message || 'Could not load cases.'; }
        finally { if (current()) button.disabled = false; }
      }
      if (!button.hasAttribute('data-wm-save')) return;
      const select = box.querySelector('select'), id = select.value, notice = box.querySelector('span');
      if (!id) { notice.textContent = 'Choose an open case.'; select.focus(); return; }
      const key = JSON.stringify([id, row.reference]);
      if (saved.has(key)) { notice.textContent = 'Already added to this case in this search.'; return; }
      if (saving.has(key)) { notice.textContent = 'Saving this citation…'; return; }
      saving.add(key);
      const toggle = article.querySelector('[data-wm-cite]');
      button.disabled = select.disabled = toggle.disabled = true;
      notice.textContent = 'Saving citation…';
      try {
        await api(`/api/v1/cases/${encodeURIComponent(id)}/evidence`, {method: 'POST', body: JSON.stringify(citation(row))});
        if (seq === generation && owner === signedInUser) saved.add(key);
        if (current()) {
          notice.textContent = 'Added as unverified evidence.';
          globalThis.osintEvidence.refreshCase?.(id);
        }
      } catch (err) { if (current()) notice.textContent = err.message || 'Could not save evidence.'; }
      finally {
        if (seq === generation) saving.delete(key);
        if (current()) button.disabled = select.disabled = toggle.disabled = false;
      }
    });
  });
})();
