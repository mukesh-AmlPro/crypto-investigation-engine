// AMLPro S1.18.06: an optional limit of searches for a case, and the choice to count searches towards a case.
'use strict';
(function () {
  const e = s => escapeHtml(s), KEY = 'amlpro_work_case';
  globalThis.workCase = {
    get() { try { const v = JSON.parse(sessionStorage.getItem(KEY)); return v && typeof v.id === 'string' && /^[\w-]{1,80}$/.test(v.id) ? v : null; } catch { return null; } },
    set(v) { try { if (v) sessionStorage.setItem(KEY, JSON.stringify(v)); else sessionStorage.removeItem(KEY); } catch { /* without storage nothing is counted, and the button keeps saying so */ } },
    // apiRaw adds this to its own requests only
    headers() { const v = globalThis.workCase.get(), user = typeof signedInUser !== 'undefined' && signedInUser; return v && user && v.user === user.id ? {'X-AMLPro-Case': v.id} : {}; }
  };
  globalThis.caseQuotaHtml = function (d, counting) {
    return `<p>${d.limit == null ? 'No limit is set.' : `Limit: <b>${e(d.limit)}</b> search${d.limit === 1 ? '' : 'es'}, set by ${e(d.set_by)} on ${e(fmtTime(d.set_at))}.`} Used: <b>${e(d.used)}</b>${d.running ? `, running now: ${e(d.running)}` : ''}` +
      `${d.remaining == null ? '' : `, left: <b>${e(d.remaining)}</b>`}.</p>` + (d.remaining === 0 ? '<div class="message error">The limit is reached. New searches for this case are refused.</div>' : '') +
      `<div class="formrow"><button class="btn secondary" type="button" id="cqCount" aria-pressed="${counting}">${counting ? 'Stop counting my searches here' : 'Count my searches towards this case'}</button></div>` +
      (d.can_set ? `<form id="cqForm" class="formrow mt"><input class="field" id="cqMax" type="number" min="1" max="100000" step="1" value="${e(d.limit ?? '')}" aria-label="Most searches for this case" placeholder="No limit"><button class="btn secondary" type="submit">Save limit</button></form><p class="hint">Leave it empty for no limit.</p>` : '') +
      `<p class="hint">${e(d.note)}</p>`;
  };
  globalThis.workCaseBarHtml = v => v ? `Your searches count towards case <b>${e(v.title || v.id)}</b>. <button class="btn secondary sm" type="button" id="cqStop">Stop</button>` : '';

  document.addEventListener('DOMContentLoaded', () => {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="cqCard"><div class="sectionhead"><div><h3 style="font-size:14px">Searches for this case</h3><small>An optional limit</small></div></div><div id="cqOut" aria-live="polite"></div></div>');
    document.querySelector('.page').insertAdjacentHTML('beforebegin', '<div class="notice hidden" id="cqBar" role="status"></div>');
    const mine = () => { const v = globalThis.workCase.get(); return v && signedInUser && v.user === signedInUser.id ? v : null; };
    const bar = () => { const v = mine(); $('cqBar').innerHTML = globalThis.workCaseBarHtml(v); $('cqBar').classList.toggle('hidden', !v); };
    const url = id => `/api/v1/cases/${encodeURIComponent(id)}/search-limit`;
    const load = async id => {
      let html;
      try { html = globalThis.caseQuotaHtml(await api(url(id)), (mine() || {}).id === id); }
      catch (err) { html = `<div class="message error">${e(err.message)}</div>`; }
      if (selectedCaseId === id) $('cqOut').innerHTML = html;
    };
    const before = openCase;
    openCase = async function (id) { const out = await before(id); if (selectedCaseId === id) load(id); return out; };
    $('cqBar').addEventListener('click', ev => { if (ev.target.closest('#cqStop')) { globalThis.workCase.set(null); bar(); if (selectedCaseId) load(selectedCaseId); } });
    $('cqCard').addEventListener('click', ev => {
      if (!ev.target.closest('#cqCount') || !selectedCaseId) return;
      globalThis.workCase.set((mine() || {}).id === selectedCaseId ? null : {id: selectedCaseId, title: $('selectedCaseTitle').textContent, user: signedInUser.id});
      bar(); load(selectedCaseId);
    });
    $('cqCard').addEventListener('submit', async ev => {
      if (ev.target.id !== 'cqForm') return;
      ev.preventDefault();
      const id = selectedCaseId, value = $('cqMax').value.trim();
      try { await api(url(id), {method: 'PUT', body: JSON.stringify({max_searches: value ? Number(value) : null})}); notify(value ? 'Search limit saved.' : 'Search limit removed.', 'success'); if (selectedCaseId === id) load(id); }
      catch (err) { notify(err.message, 'error'); }
    });
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); bar(); } }, 500);
  });
})();
