// S13.4: search across the signed-in user's own cases, notes, investigations and exact-address labels, with saved queries.
'use strict';
(function () {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const TITLES = {cases: 'Cases', notes: 'Case notes', investigations: 'Saved investigations', labels: 'Address labels'};
  const ROW = {
    cases: r => `<button class="secondary" type="button" data-open-case="${esc(r.id)}">${esc(r.title)}</button> <span class="hint">${esc(r.status)} · ${esc(r.network || '')} ${esc(r.subject_address || '')}</span>`,
    notes: r => `<button class="secondary" type="button" data-open-case="${esc(r.case_id)}">${esc(r.case_title)}</button> <span class="hint">${esc(String(r.created_at).slice(0, 10))} · ${esc(r.author)}</span><br>${esc(r.excerpt)}`,
    investigations: r => `${esc(r.title)} <span class="hint">${esc(r.network || '')} ${esc(r.address || '')}</span>`,
    labels: r => `${esc(r.label)} <span class="hint">${esc(r.network)} · ${esc(r.category)} · ${esc(r.classification)} · ${esc(r.source)}</span>`,
  };
  function resultsHtml(d) {
    const parts = Object.entries(d.results || {}).filter(([, v]) => v.length).map(([k, v]) =>
      `<h4 style="margin:8px 0 2px">${esc(TITLES[k] || k)} (${v.length})</h4><ul style="margin:0 0 0 18px">${v.map(r => `<li>${(ROW[k] || (x => esc(JSON.stringify(x))))(r)}</li>`).join('')}</ul>`);
    return (parts.length ? parts.join('') : '<p class="hint">Nothing found.</p>') + `<p class="hint">${esc(d.note || '')}</p>`;
  }
  function query(card) {
    const v = r => card.querySelector(`[data-role="${r}"]`).value.trim();
    return {text: v('q'), network: v('net'), case_status: v('status'), date_from: v('from'), date_to: v('to')};
  }
  async function run(card, body, url) {
    const out = card.querySelector('[data-role="out"]');
    try { out.innerHTML = resultsHtml(await api(url || '/api/v1/search', {method: 'POST', body: body ? JSON.stringify(body) : undefined})); }
    catch (e) { out.innerHTML = `<div class="message error">${esc(e.message)}</div>`; }
    out.querySelectorAll('[data-open-case]').forEach(b => b.addEventListener('click', () => { if (typeof openCase === 'function') openCase(b.dataset.openCase); }));
  }
  async function loadSaved(card) {
    const box = card.querySelector('[data-role="saved"]');
    try {
      const d = await api('/api/v1/search/saved');
      box.innerHTML = (d.items || []).map(s => `<button class="secondary" type="button" data-run-saved="${esc(s.id)}">${esc(s.name)}</button> `).join('');
      box.querySelectorAll('[data-run-saved]').forEach(b => b.addEventListener('click', () => run(card, null, `/api/v1/search/saved/${encodeURIComponent(b.dataset.runSaved)}/run`)));
    } catch (e) { box.innerHTML = ''; }
  }
  function install() {
    const host = document.getElementById('casesCard');
    if (!host || document.getElementById('workspaceSearch') || typeof api !== 'function') return;
    const card = document.createElement('div');
    card.id = 'workspaceSearch';
    card.style.cssText = 'margin-bottom:14px';
    card.innerHTML = '<h2 style="font-size:15px">Search your work</h2><form data-role="form" class="formrow" style="flex-wrap:wrap;gap:6px">' +
      '<input class="field" data-role="q" maxlength="200" placeholder="Words, address or case title" aria-label="Search text" style="flex:1;min-width:220px">' +
      '<input class="field" data-role="net" maxlength="40" placeholder="Network (optional)" aria-label="Network" style="width:150px">' +
      '<select class="field" data-role="status" aria-label="Case status"><option value="">Any status</option><option value="open">Open</option><option value="in_progress">In progress</option><option value="pending_review">Pending review</option><option value="closed">Closed</option></select>' +
      '<input class="field" type="date" data-role="from" aria-label="Created from"><input class="field" type="date" data-role="to" aria-label="Created to">' +
      '<button type="submit">Search</button><button class="secondary" type="button" data-role="ask" title="Reads the search box as a sentence, e.g. closed cases on tron after 2026-01-01 mentioning bridge">Read as sentence</button>' +
      '<button class="secondary" type="button" data-role="save">Save search</button></form>' +
      '<div data-role="saved" style="margin-top:6px"></div><div data-role="out" aria-live="polite"></div>';
    host.prepend(card);
    card.querySelector('[data-role="form"]').addEventListener('submit', ev => { ev.preventDefault(); run(card, query(card)); });
    // S9.5: rule-based reading of a sentence into filters; the filters used are shown above the results.
    card.querySelector('[data-role="ask"]').addEventListener('click', async () => {
      const out = card.querySelector('[data-role="out"]');
      const text = card.querySelector('[data-role="q"]').value.trim();
      if (text.length < 2) return;
      try {
        const d = await api('/api/v1/search/ask', {method: 'POST', body: JSON.stringify({text})});
        out.innerHTML = `<p class="hint">Understood: ${esc((d.understood || []).join('; ') || 'nothing specific, searched the words')}. ${esc(d.note)}</p>` + resultsHtml(d);
        out.querySelectorAll('[data-open-case]').forEach(b => b.addEventListener('click', () => { if (typeof openCase === 'function') openCase(b.dataset.openCase); }));
      } catch (e) { out.innerHTML = `<div class="message error">${esc(e.message)}</div>`; }
    });
    card.querySelector('[data-role="save"]').addEventListener('click', async () => {
      const name = (prompt('Name for this saved search:') || '').trim();
      if (!name) return;
      try { await api('/api/v1/search/saved', {method: 'POST', body: JSON.stringify({name, query: query(card)})}); loadSaved(card); }
      catch (e) { card.querySelector('[data-role="out"]').innerHTML = `<div class="message error">${esc(e.message)}</div>`; }
    });
    loadSaved(card);
    loadDeadlines(card);
    refreshHome();
    loadOnboarding(card);
    const kb = document.createElement('div');
    kb.innerHTML = '<button class="secondary" type="button" data-role="kanban-toggle">Show case board</button><div data-role="kanban" style="margin-top:8px"></div>';
    card.insertBefore(kb, card.querySelector('[data-role="out"]'));
    kb.querySelector('[data-role="kanban-toggle"]').addEventListener('click', () => loadKanban(kb.querySelector('[data-role="kanban"]')));
  }
  // S8.17.06: case board by status; moving a card changes the case status through the normal case API (same permissions).
  const COLS = [['open', 'Open'], ['in_progress', 'In progress'], ['pending_review', 'Pending review'], ['closed', 'Closed']];
  function kanbanHtml(items) {
    return '<div style="display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:8px">' + COLS.map(([k, t], i) =>
      `<div style="border:1px solid var(--line);border-radius:8px;padding:6px"><b>${t}</b>` + items.filter(c => c.status === k).map(c =>
        `<div style="border-top:1px solid var(--line);padding:4px 0"><button class="secondary" type="button" data-open-case="${esc(c.id)}">${esc(c.title)}</button>` +
        `<span class="hint"> ${esc(c.priority || '')}</span><br>` +
        (i > 0 ? `<button class="secondary" type="button" data-move="${esc(c.id)}" data-to="${COLS[i - 1][0]}" aria-label="Move left">◀</button>` : '') +
        (i < 3 ? `<button class="secondary" type="button" data-move="${esc(c.id)}" data-to="${COLS[i + 1][0]}" aria-label="Move right">▶</button>` : '') +
        '</div>').join('') + '</div>').join('') + '</div>';
  }
  async function loadKanban(box) {
    try {
      const d = await api('/api/v1/cases?limit=200');
      box.innerHTML = kanbanHtml(d.items || []);
      box.querySelectorAll('[data-open-case]').forEach(b => b.addEventListener('click', () => { if (typeof openCase === 'function') openCase(b.dataset.openCase); }));
      box.querySelectorAll('[data-move]').forEach(b => b.addEventListener('click', async () => {
        try { await api('/api/v1/cases/' + encodeURIComponent(b.dataset.move), {method: 'PATCH', body: JSON.stringify({status: b.dataset.to})}); loadKanban(box); }
        catch (e) { box.insertAdjacentHTML('afterbegin', `<div class="message error">${esc(e.message)}</div>`); }
      }));
    } catch (e) { box.innerHTML = `<div class="message error">${esc(e.message)}</div>`; }
  }
  // S12.19.02: first-run checklist until every step is done.
  async function loadOnboarding(card) {
    try {
      const d = await api('/api/v1/onboarding');
      if (d.done >= d.total) return;
      const box = document.createElement('div');
      box.innerHTML = `<p class="hint" style="margin:4px 0">Getting started (${esc(d.done)} of ${esc(d.total)}): ` +
        d.steps.map(s => s.done ? `<s>${esc(s.title)}</s>` : `<a href="${esc(s.link)}">${esc(s.title)}</a>`).join(' · ') + '</p>';
      card.insertBefore(box, card.children[1] || null);
    } catch (e) { /* optional */ }
  }
  // S11.9: investigator home summary (own records only).
  function homeHtml(h) {
    const st = h.cases_by_status || {}, al = h.open_alerts_by_severity || {};
    const sev = ['critical', 'high', 'medium', 'low'].filter(k => al[k]).map(k => `${al[k]} ${k}`).join(', ') || 'none';
    const summary = `<p class="hint" style="margin:4px 0">Your work: ${esc(st.open || 0)} open, ${esc(st.in_progress || 0)} in progress, ` +
      `${esc(st.pending_review || 0)} pending review, ${esc(st.closed || 0)} closed cases · open alerts: ${esc(sev)} · ` +
      `tasks: ${esc(h.my_open_tasks || 0)} open${h.my_overdue_tasks ? ', <b>' + esc(h.my_overdue_tasks) + ' overdue</b>' : ''}</p>`;
    const p = h.plan_usage;
    if (!p?.usage?.wallet_searches || !p.usage.transaction_searches) {
      return summary + '<p class="hint">Monthly membership usage unavailable.</p>';
    }
    const metrics = [['Wallet searches', p.usage.wallet_searches], ['Transaction searches', p.usage.transaction_searches]];
    return summary + `<p class="hint">Membership: ${esc(p.plan)} · UTC month ${esc(p.period)} · ` +
      metrics.map(([name, v]) => `${name}: ${esc(v.used)} used, ${esc(v.reserved)} in progress, ` +
        (v.unlimited ? 'no limit' : `${esc(v.remaining)} remaining / ${esc(v.limit)}`)).join(' · ') + '</p>';
  }
  async function refreshHome() {
    const card = document.getElementById('workspaceSearch');
    if (!card) return;
    card.querySelector('[data-role="home-summary"]')?.remove();
    const user = typeof signedInUser === 'undefined' ? null : signedInUser;
    if (!user) return;
    const box = document.createElement('div');
    box.dataset.role = 'home-summary';
    card.insertBefore(box, card.children[1] || null);
    try {
      const h = await api('/api/v1/home');
      if (signedInUser === user) box.innerHTML = homeHtml(h);
    } catch (e) { box.remove(); }
  }
  // S8.17.07: the user's open tasks and legal deadlines across cases, overdue first.
  async function loadDeadlines(card) {
    try {
      const d = await api('/api/v1/case-deadlines');
      if (!(d.items || []).length) return;
      const box = document.createElement('div');
      box.innerHTML = `<h3 style="font-size:14px;margin:10px 0 2px">Your open deadlines${d.overdue ? ` (${d.overdue} overdue)` : ''}</h3><ul style="margin:0 0 0 18px">` +
        d.items.slice(0, 10).map(t => `<li>${t.overdue ? '<b style="color:#c0392b">overdue</b> ' : ''}${esc(t.due_date || 'no date')} · ${esc(t.title)} ` +
          `<button class="secondary" type="button" data-open-case="${esc(t.case_id)}">${esc(t.case_title)}</button></li>`).join('') + '</ul>';
      card.insertBefore(box, card.querySelector('[data-role="out"]'));
      box.querySelectorAll('[data-open-case]').forEach(b => b.addEventListener('click', () => { if (typeof openCase === 'function') openCase(b.dataset.openCase); }));
    } catch (e) { /* none */ }
  }
  globalThis.workspaceSearchUi = {resultsHtml, kanbanHtml, homeHtml, refreshHome};
  if (typeof document !== 'undefined') {
    document.addEventListener('amlpro:workspace-ready', install);
    document.addEventListener('amlpro:workspace-hidden', () => document.getElementById('workspaceSearch')?.remove());
  }
})();
