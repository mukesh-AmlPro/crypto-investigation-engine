// AMLPro S7.17.01: workspace review policy (Screening page). Super Admin edits; everyone sees the active policy.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  let state = null;

  function formHtml(d) {
    const p = d.policy, dis = d.can_edit ? '' : ' disabled';
    const opts = Object.keys(d.templates).map(k => `<option value="${e(k)}"${k === p.jurisdiction ? ' selected' : ''}>${e(k.toUpperCase())}</option>`).join('');
    const cats = d.categories.map(c => `<label class="hint"><input type="checkbox" value="${e(c)}"${p.always_review.includes(c) ? ' checked' : ''}${dis}> ${e(c)}</label>`).join(' ');
    return `<p class="hint">Version ${e(p.version)}${p.saved_by ? ` · saved by ${e(p.saved_by)} on ${e(p.saved_at)}` : ' · not saved yet, using the generic template'}</p>` +
      `<div class="formrow"><label class="hint">Template <select class="field" id="wpJur"${dis}>${opts}</select></label>` +
      `<label class="hint">Review at risk score <input class="field" id="wpScore" type="number" min="1" max="100" value="${e(p.review_score)}" style="width:80px"${dis}></label>` +
      `<label class="hint">Keep records (years) <input class="field" id="wpYears" type="number" min="1" max="50" value="${e(p.retention_years ?? '')}" style="width:80px"${dis}></label></div>` +
      `<div class="formrow"><label class="hint">Reporting authority <input class="field" id="wpAuth" value="${e(p.authority)}" maxlength="200" style="width:360px"${dis}></label></div>` +
      `<div class="hint">Always review: <span id="wpCats">${cats}</span></div>` +
      `<label class="hint mt" style="display:block"><input type="checkbox" id="wpRelease"${p.external_release ? ' checked' : ''}${dis}> Case content may leave AMLPro only after the case reviewer or the Super Admin released exactly that content</label>` +
      `<div id="wpTravel">${travelHtml(d, p.jurisdiction)}</div>` +
      `<textarea class="field mt" id="wpNotes" rows="2" maxlength="1000" placeholder="Notes"${dis}>${e(p.notes)}</textarea>` +
      (d.can_edit ? '<div class="formrow mt"><button class="btn" type="button" id="wpSave">Save policy</button></div>'
        : '<p class="hint">Only the Super Admin can change this policy.</p>');
  }

  // S7.23: Travel Rule reference for the chosen template (rendered by screening-transfer.js when it is loaded).
  function travelHtml(d, code) {
    const t = d.travel_rule && Object.prototype.hasOwnProperty.call(d.travel_rule, code) ? d.travel_rule[code] : null;
    if (!t) return '<p class="hint">No Travel Rule reference is kept for this template.</p>';
    return typeof globalThis.travelRuleHtml === 'function' ? globalThis.travelRuleHtml(t) : '';
  }

  function show(text, kind) { const m = el('wpMsg'); m.textContent = text; m.className = 'message ' + (kind || ''); }

  async function load() {
    if (!el('wpForm')) return;
    try { state = await api('/api/v1/workspace/policy'); el('wpForm').innerHTML = formHtml(state); bind(); }
    catch (err) { el('wpForm').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  function bind() {
    if (!state.can_edit) return;
    el('wpJur').addEventListener('change', () => { const t = state.templates[el('wpJur').value]; if (t) el('wpAuth').value = t.authority;
      el('wpTravel').innerHTML = travelHtml(state, el('wpJur').value); });
    el('wpSave').addEventListener('click', async () => {
      const body = {jurisdiction: el('wpJur').value, review_score: Number(el('wpScore').value),
        always_review: [...el('wpCats').querySelectorAll('input:checked')].map(i => i.value),
        retention_years: el('wpYears').value ? Number(el('wpYears').value) : null, authority: el('wpAuth').value.trim(), notes: el('wpNotes').value, external_release: el('wpRelease').checked};
      el('wpSave').disabled = true;
      try { const r = await api('/api/v1/workspace/policy', {method: 'PUT', body: JSON.stringify(body)});
        show(`Policy saved as version ${r.policy.version}. It applies to new wallet lookups.`, 'success'); load(); }
      catch (err) { show(err.message, 'error'); el('wpSave').disabled = false; }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('wpForm')) return;
    const onPage = () => { if ((location.hash || '').slice(1) === 'screen' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.workspacePolicyUx = {formHtml, travelHtml};
})();
