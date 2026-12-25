// AMLPro S9.14.05: checklists that a colleague or the Super Admin approves, and their steps on a case.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const LIBRARY = '/api/v1/team-playbooks', when = t => e(fmtTime(t));
  const STATUS = {pending: 'waiting for review', returned: 'returned, needs a new version', approved: 'approved'};

  // The library on the Playbooks page.
  globalThis.teamPlaybooksHtml = function (d) {
    if (!d.items.length) return `<p>No checklist here yet. Write one below.</p><p class="hint">${e(d.note)}</p>`;
    return d.items.map(v => `<details class="mt"><summary><b>${e(v.title)}</b> · version ${e(v.version)} · ${e(STATUS[v.status] || v.status)}</summary>` +
      (v.objective ? `<p>${e(v.objective)}</p>` : '') + `<ol>${v.steps.map(s => `<li>${e(s)}</li>`).join('')}</ol>` +
      `<p class="hint">Written by ${e(v.author_email)}, ${when(v.created_at)}. ` + (v.review ? `${v.review.outcome === 'approved' ? 'Approved' : 'Returned'} by ${e(v.review.by)}${v.review.by_author ? ' (also the author)' : ''}, ${when(v.review.at)}.${v.review.note ? ' ' + e(v.review.note) : ''}`
        : `Reviewer: ${e(v.reviewer_email || 'Super Admin')}.`) + (v.usable_by ? ` Usable by: ${e(v.usable_by)}.` : '') + '</p>' +
      (v.can_review ? `<div class="formrow"><input class="field" maxlength="1000" data-tp-note="${e(v.id)}" aria-label="Review note" placeholder="Review note (needed to return it)"><button class="btn secondary sm" type="button" data-tp-review="approved" data-version="${e(v.id)}">Approve</button>` +
        `<button class="btn secondary sm" type="button" data-tp-review="returned" data-version="${e(v.id)}">Return</button></div>` : '') +
      (v.can_add_version ? `<button class="btn secondary sm" type="button" data-tp-new="${e(v.id)}">Write a new version</button>` : '') + '</details>').join('') +
      (d.partial ? '<p class="hint"><b>Only the newest versions are listed.</b></p>' : '') + `<p class="hint">${e(d.note)}</p>`;
  };

  // The checklists of one case.
  globalThis.casePlaybooksHtml = function (d, canEdit) {
    if (!d.items.length) return '<p>No checklist on this case.</p>';
    return d.items.map(i => `<h4 class="mt">${e(i.title)} <span class="hint">version ${e(i.version)} · ${e(i.done)} of ${e(i.total)} steps marked · added by ${e(i.applied_by)}, ${when(i.applied_at)}</span></h4><div class="tablewrap">` +
      table(['Step', 'Marked', 'By', ''], i.steps.map(s => [`${e(s.step)}. ${e(s.text)}`, s.done ? 'done' : 'open', s.by ? `${e(s.by)}<br><span class="hint">${when(s.at)}${s.note ? ' · ' + e(s.note) : ''}${s.changes > 1 ? ` · changed ${e(s.changes)} times` : ''}</span>` : '—',
        canEdit ? `<button class="btn secondary sm" type="button" data-cpb-run="${e(i.id)}" data-step="${e(s.step)}" data-done="${s.done ? '0' : '1'}">${s.done ? 'Open again' : 'Mark as done'}</button>` : ''])) + '</div>').join('') + `<p class="hint">${e(d.note)}</p>`;
  };

  function library() {
    const page = document.querySelector('.page[data-page="playbooks"]');
    if (!page) return;
    page.insertAdjacentHTML('beforeend', '<div class="card mt"><div class="sectionhead"><div><h2>Our checklists</h2><small>Written here, approved by someone else, then used on cases</small></div></div><div id="tpList" aria-live="polite"></div>' +
      '<form id="tpForm" class="grid mt" style="gap:8px"><h3 id="tpFormTitle" style="font-size:14px;margin:0">Write a checklist</h3><input class="field" id="tpTitle" required minlength="3" maxlength="160" placeholder="Title" aria-label="Title">' +
      '<input class="field" id="tpObjective" maxlength="1000" placeholder="What it is for (optional)" aria-label="What it is for"><textarea class="field" id="tpSteps" rows="6" required placeholder="One step on each line" aria-label="Steps, one on each line"></textarea>' +
      '<input class="field" id="tpReviewer" type="email" maxlength="254" placeholder="Reviewer e-mail (empty: Super Admin)" aria-label="Reviewer e-mail"><div class="formrow"><button class="btn" type="submit">Send for review</button><button class="btn secondary hidden" type="button" id="tpCancel">Cancel new version</button></div></form><div id="tpMsg" class="message hidden" role="status"></div></div>');
    let items = [], editing = null;
    const load = async () => {
      try { const d = await api(LIBRARY); items = d.items; $('tpList').innerHTML = globalThis.teamPlaybooksHtml(d); }
      catch (err) { $('tpList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    };
    const edit = v => {
      editing = v ? v.playbook_id : null;
      $('tpTitle').value = v ? v.title : ''; $('tpObjective').value = v ? v.objective : ''; $('tpSteps').value = v ? v.steps.join('\n') : ''; $('tpReviewer').value = v ? v.reviewer_email || '' : '';
      $('tpFormTitle').textContent = v ? `New version of "${v.title}"` : 'Write a checklist'; $('tpCancel').classList.toggle('hidden', !v);
    };
    $('tpCancel').addEventListener('click', () => edit(null));
    $('tpForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const button = $('tpForm').querySelector('[type="submit"]');
      button.disabled = true;
      try {
        await api(editing ? `${LIBRARY}/${encodeURIComponent(editing)}/versions` : LIBRARY, {method: 'POST', body: JSON.stringify({title: $('tpTitle').value, objective: $('tpObjective').value,
          steps: $('tpSteps').value.split('\n').filter(s => s.trim()), reviewer_email: $('tpReviewer').value.trim()})});
        edit(null); msg($('tpMsg'), 'Sent for review. It can be used on a case after approval.', 'success'); await load();
      } catch (err) { msg($('tpMsg'), err.message, 'error'); } finally { button.disabled = false; }
    });
    $('tpList').addEventListener('click', async ev => {
      const fresh = ev.target.closest('[data-tp-new]'), review = ev.target.closest('[data-tp-review]');
      if (fresh) { edit(items.find(v => v.id === fresh.dataset.tpNew)); $('tpTitle').focus(); return; }
      if (!review) return;
      const id = review.dataset.version, note = Array.from($('tpList').querySelectorAll('[data-tp-note]')).find(x => x.dataset.tpNote === id);
      review.disabled = true;
      try { await api(`${LIBRARY}/versions/${encodeURIComponent(id)}/review`, {method: 'POST', body: JSON.stringify({outcome: review.dataset.tpReview, note: note ? note.value : ''})}); msg($('tpMsg'), 'Review saved.', 'success'); await load(); }
      catch (err) { review.disabled = false; msg($('tpMsg'), err.message, 'error'); }
    });
    const onPage = () => { if ((location.hash || '').slice(1) === 'playbooks' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  }

  function onCase() {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="cpbCard"><div class="sectionhead"><div><h3 style="font-size:14px">Checklists</h3><small>Approved checklists on this case</small></div></div><div id="cpbOut" aria-live="polite"></div>' +
      '<div class="formrow mt hidden" id="cpbAdd"><select class="field" id="cpbPick" aria-label="Approved checklist"></select><button class="btn secondary" type="button" id="cpbApply">Use on this case</button></div></div>');
    let canEdit = false;
    const base = id => `/api/v1/cases/${encodeURIComponent(id)}/playbooks`;
    const show = (id, d) => { if (selectedCaseId === id) $('cpbOut').innerHTML = globalThis.casePlaybooksHtml(d, canEdit); };
    const fail = (id, err) => { if (selectedCaseId === id) $('cpbOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; };
    const load = async id => {
      $('cpbOut').innerHTML = ''; $('cpbAdd').classList.add('hidden');
      try {
        const [d, c, lib] = await Promise.all([api(base(id)), api('/api/v1/cases/' + encodeURIComponent(id)), api(LIBRARY)]);
        if (selectedCaseId !== id) return;
        canEdit = c.can_edit !== false && c.status !== 'closed';
        show(id, d);
        const on = new Set(d.items.map(i => i.version_id)), offer = lib.items.filter(v => v.status === 'approved' && !on.has(v.id));
        $('cpbPick').innerHTML = offer.map(v => `<option value="${e(v.id)}">${e(v.title)} (version ${e(v.version)})</option>`).join('');
        $('cpbAdd').classList.toggle('hidden', !canEdit || !offer.length);
      } catch (err) { fail(id, err); }
    };
    const before = openCase;
    openCase = async function (id) { const out = await before(id); if (selectedCaseId === id) load(id); return out; };
    $('cpbApply').addEventListener('click', async () => {
      const id = selectedCaseId, version = $('cpbPick').value;
      if (!id || !version) return;
      $('cpbApply').disabled = true;
      try { await api(base(id), {method: 'POST', body: JSON.stringify({version_id: version})}); if (selectedCaseId === id) await load(id); }
      catch (err) { notify(err.message, 'error'); } finally { $('cpbApply').disabled = false; }
    });
    $('cpbOut').addEventListener('click', async ev => {
      const button = ev.target.closest('[data-cpb-run]'), id = selectedCaseId;
      if (!button || !id) return;
      const done = button.dataset.done === '1', note = done ? '' : prompt('Why is this step open again?');
      if (note === null) return;
      button.disabled = true;
      try { show(id, await api(`${base(id)}/${encodeURIComponent(button.dataset.cpbRun)}/steps/${encodeURIComponent(button.dataset.step)}`, {method: 'POST', body: JSON.stringify({done, note})})); }
      catch (err) { button.disabled = false; notify(err.message, 'error'); }
    });
  }
  document.addEventListener('DOMContentLoaded', () => { library(); onCase(); });
})();
