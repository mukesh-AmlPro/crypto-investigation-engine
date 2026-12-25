// AMLPro S9.14.04: a plain summary of the case for the client. Fixed rules, no AI; the investigator edits it before use.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const list = (items, cls) => items.map(x => `<div class="${cls}">${e(x)}</div>`).join('');
  globalThis.caseExplainHtml = function (d, canEdit) {
    return list(d.warnings, 'message error') + `<p class="hint">${e(d.note)}</p>` + (d.left_out.length ? `<ul class="hint">${d.left_out.map(x => `<li>${e(x)}</li>`).join('')}</ul>` : '') +
      `<textarea class="field" rows="20" maxlength="20000" style="width:100%" id="cexText" aria-label="Summary for the client"${canEdit ? '' : ' readonly'}></textarea>` +
      (canEdit ? '<div class="formrow mt"><button class="btn" type="button" id="cexSave">Save edited text</button></div>' : '') + '<div id="cexMsg" class="message hidden" role="status"></div><div id="cexSaved">' + globalThis.caseExplainSavedHtml(d.saved) + '</div>';
  };
  globalThis.caseExplainFreshHtml = text => `<details open class="mt"><summary><b>New draft with the current findings</b></summary><p class="hint">Your own text is still in the box above. Correct it where needed, then save again.</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${e(text)}</pre></details>`;
  globalThis.caseExplainSavedHtml = saved => !saved.length ? '' : '<h4 class="mt">Saved texts</h4>' + saved.map(s => `<details><summary>Version ${e(s.version)} · ${e(s.created_by)} · ${e(fmtTime(s.created_at))}` +
    (s.findings_changed_since ? ' · <b>the findings changed after this text</b>' : '') + `</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${e(s.text)}</pre></details>`).join('');

  document.addEventListener('DOMContentLoaded', () => {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="cexCard"><div class="sectionhead"><div><h3 style="font-size:14px">Summary for the client</h3><small>What is confirmed, estimated and unknown, in plain words</small></div>' +
      '<button class="btn secondary" type="button" id="cexBtn">Write a draft</button></div><div id="cexOut"></div></div>');
    let basis = null;
    const url = id => `/api/v1/cases/${encodeURIComponent(id)}/client-explanation`;
    const before = openCase;
    openCase = async function (id) { if (id !== selectedCaseId) { $('cexOut').innerHTML = ''; basis = null; } return before(id); };  // saving elsewhere on the same case keeps the text being edited
    $('cexCard').addEventListener('click', async ev => {
      const id = selectedCaseId, button = ev.target.closest('#cexBtn, #cexSave');
      if (!button || !id) return;
      const draft = button.id === 'cexBtn';
      if (draft && $('cexText') && $('cexText').value !== $('cexText').defaultValue && !confirm('Replace the text you are editing with a new draft?')) return;
      button.disabled = true;
      try {
        if (draft) {
          const [d, c] = await Promise.all([api(url(id)), api('/api/v1/cases/' + encodeURIComponent(id))]);
          if (selectedCaseId !== id) return;
          basis = d.basis_sha256;
          $('cexOut').innerHTML = globalThis.caseExplainHtml(d, c.can_edit !== false && c.status !== 'closed');
          $('cexText').defaultValue = d.draft; $('cexText').value = d.draft;
        } else {
          const r = await api(url(id), {method: 'POST', body: JSON.stringify({text: $('cexText').value, basis_sha256: basis})});
          if (selectedCaseId !== id) return;
          $('cexText').defaultValue = $('cexText').value;
          $('cexSaved').innerHTML = globalThis.caseExplainSavedHtml(r.saved);
          msg($('cexMsg'), [`Saved as version ${r.version}. Nothing was sent to the client.`, ...r.warnings].join(' '), r.warnings.length ? 'error' : 'success');
        }
      } catch (err) {
        if (selectedCaseId !== id) return;
        if (draft) { $('cexOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; return; }
        msg($('cexMsg'), err.message, 'error');
        if (err.status !== 409) return;
        try {  // the text stays in the box; the new draft is shown beside it for comparison
          const d = await api(url(id));
          if (selectedCaseId !== id || d.basis_sha256 === basis) return;
          basis = d.basis_sha256;
          $('cexSaved').innerHTML = globalThis.caseExplainFreshHtml(d.draft) + globalThis.caseExplainSavedHtml(d.saved);
        } catch { /* the first message stays */ }
      } finally { button.disabled = false; }
    });
  });
})();
