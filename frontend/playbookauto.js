// AMLPro S9.10.01: the automatic steps of an approved checklist on a case. A result ticks no step.
'use strict';
(function () {
  const e = s => escapeHtml(s), STATE = {checked: 'checked', incomplete: 'checked in part', failed: 'not checked'};
  const list = (title, items) => items.length ? `<p style="margin:6px 0 0"><b>${title}</b></p><ul style="margin:0">${items.map(x => `<li style="overflow-wrap:anywhere">${e(x)}</li>`).join('')}</ul>` : '';
  function autoHtml(d, canEdit) {
    return d.items.map(i => {
      const run = i.latest, by = new Map((run ? run.results : []).map(r => [r.step, r]));
      return `<section class="mt" aria-label="${e(i.title)}"><h4>${e(i.title)} <span class="hint">version ${e(i.version)}${run ? ` · run ${e(i.runs)}, started by ${e(run.started_by)}, ${e(fmtTime(run.started_at))}${run.finished ? '' : `, ${e(run.remaining.length)} ${run.remaining.length === 1 ? 'step' : 'steps'} left`}` : ' · not run yet'}</span></h4>` +
        `<div class="tablewrap">${table(['Step', 'State', 'Result'], i.steps.map(s => { const r = by.get(s.step); return [`${e(s.step)}. ${e(s.text)}<br><span class="hint">${e(s.does)}</span>`, r ? `<b>${e(STATE[r.state] || r.state)}</b><br><span class="hint">${e(fmtTime(r.at))}${r.tries > 1 ? `, try ${e(r.tries)}` : ''}</span>` : 'open',
          !r ? '' : (r.state === 'failed' ? '' : r.found.length ? list(`Found (${r.found.length})`, r.found) : `<p style="margin:0">Nothing found in ${e(r.checked)} ${r.checked === 1 ? 'record' : 'records'}.</p>`) + list('Not known', r.gaps) + list('Limits', r.limits)]; }))}</div>` +
        (canEdit ? `<div class="formrow mt"><button class="btn secondary sm" type="button" data-auto-run="${e(i.case_playbook_id)}">${run && !run.finished ? 'Go on' : run ? 'Run again' : 'Run the automatic steps'}</button></div>` : '') + '</section>';
    }).join('') + (d.items.length ? `<p class="hint">${e(d.note)}</p>` : '');
  }
  const helpHtml = checks => `<details class="mt"><summary>Steps that AMLPro can carry out by itself</summary><p class="hint">End a step with one of these marks. The person who approves the checklist approves the mark too. The result is shown on the case; you still mark the step yourself.</p><ul>${Object.entries(checks).map(([k, v]) => `<li><code>[auto:${e(k)}]</code> ${e(v)}</li>`).join('')}</ul></details>`;
  const CHECKS = {sanctions: 'Compare the wallets of the case with the stored sanctions lists', labels: 'Collect the labels of the wallets of the case, with source and expiry', incidents: 'Look for the wallets and transactions of the case in reviewed incident reports',
    evidence_files: 'Read the last integrity check of each evidence file', saved_traces: 'Check the saved traces for a changed copy and for missing history', report_quality: 'Go through the report quality list'};
  globalThis.playbookAutoUi = {autoHtml, helpHtml, CHECKS};

  document.addEventListener('DOMContentLoaded', () => {
    const steps = $('tpSteps');
    if (steps) steps.insertAdjacentHTML('afterend', helpHtml(CHECKS));
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt hidden" id="cpaCard"><div class="sectionhead"><div><h3 style="font-size:14px">Automatic steps of the checklists</h3><small>Fixed rules on stored records. No provider, no AI, no search used.</small></div></div><div id="cpaOut" aria-live="polite"></div></div>');
    let canEdit = false;
    const show = (id, d) => { if (selectedCaseId !== id) return; $('cpaCard').classList.toggle('hidden', !d.items.length); $('cpaOut').innerHTML = autoHtml(d, canEdit); };
    const base = id => `/api/v1/cases/${encodeURIComponent(id)}/playbooks`;
    async function load(id) {
      try { const [d, c] = await Promise.all([api(base(id) + '/auto'), api('/api/v1/cases/' + encodeURIComponent(id))]); canEdit = c.can_edit !== false && c.status !== 'closed'; show(id, d); }
      catch (err) { if (selectedCaseId === id) { $('cpaCard').classList.remove('hidden'); $('cpaOut').innerHTML = `<div class="message error">The automatic steps could not be loaded, so their state is unknown. ${e(err.message)}</div>`; } }
    }
    const before = openCase;
    openCase = async function (id) { const out = await before(id); if (selectedCaseId === id) load(id); return out; };
    $('cpbApply')?.addEventListener('click', () => setTimeout(() => { if (selectedCaseId) load(selectedCaseId); }, 1200));
    $('cpaOut').addEventListener('click', async ev => {
      const b = ev.target.closest('[data-auto-run]'), id = selectedCaseId;
      if (!b || !id) return;
      const run = b.dataset.autoRun;
      b.disabled = true; b.textContent = 'Running…';
      try {
        for (let turn = 0; turn < 24 && selectedCaseId === id; turn++) {   // 40 steps at most, five for each request; leaving the case stops the run
          const d = await api(`${base(id)}/${encodeURIComponent(run)}/auto`, {method: 'POST'}), item = d.items.find(i => i.case_playbook_id === run);
          show(id, d);
          if (!item || !item.latest || item.latest.finished) break;
        }
      } catch (err) { notify(err.message, 'error'); if (selectedCaseId === id) load(id); }
    });
  });
})();
