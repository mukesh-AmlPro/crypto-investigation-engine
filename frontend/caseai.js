// AMLPro case assistant (LLM, optional): draft summary with evidence citations; the analyst decides what to save.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  let enabled = false, last = null;

  function resultHtml(r) {
    const cite = t => e(t).replace(/\[(E\d+)\]/g, '<sup class="mono">[$1]</sup>');
    return `<div class="an-summary"><b>Draft summary</b> <span class="hint">(${e(r.provider)} · ${e(r.model)})</span><p>${cite(r.summary || 'The model gave no sentence with valid citations.')}</p>` +
      ((r.flags || []).length ? `<p class="hint">⚠ Check: ${e(r.flags.join('; '))}</p>` : '') +
      ((r.attributions_removed || []).length ? `<p class="message error">${r.attributions_removed.length} attribution claim(s) removed because the cited evidence does not name that entity: ${e(r.attributions_removed.map(x => x.entity + ' (' + (x.citations || []).join(', ') + ')').join('; '))}.</p>` : '') +
      ((r.prompt_injection_review || []).length ? `<p class="notice">Instruction-like text was found in ${r.prompt_injection_review.length} evidence item(s) and sent to the model only as quoted data: ${e(r.prompt_injection_review.map(x => x.evidence_id + ' (' + (x.reasons || []).join(', ') + ')').join('; '))}. Check sentences citing them.</p>` : '') +
      ((r.sentences_removed || []).length ? `<details><summary class="hint">${r.sentences_removed.length} sentence(s) removed (no valid citation)</summary><p class="hint">${e(r.sentences_removed.join(' '))}</p></details>` : '') +
      uncertaintyHtml(r.uncertainty) + feedbackHtml(r) +
      `<details><summary class="hint">Evidence used (${(r.evidence || []).length})</summary><ol class="hint">${(r.evidence || []).map(x => `<li><b>${e(x.id)}</b> ${e(x.text)}</li>`).join('')}</ol></details>` +
      (r.summary ? '<div class="formrow mt"><button class="btn" type="button" id="caiSave">Save as Automated finding</button><span class="hint">Only after you have checked the citations.</span></div>' : '') + '</div>';
  }

  // S9.13.04: let the analyst say whether each deterministic check was right, so noisy rules can be fixed.
  function feedbackHtml(r) {
    const items = [...(r.flags || []).map(t => ['flag', t]),
      ...(r.attributions_removed || []).map(x => ['attribution_removed', x.reason || x.entity]),
      ...(r.prompt_injection_review || []).map(x => ['prompt_injection', x.evidence_id + ' (' + (x.reasons || []).join(', ') + ')'])];
    if (!items.length) return '';
    const btn = (kind, item, verdict, label) => `<button class="btn secondary" type="button" data-fb-kind="${e(kind)}" data-fb-verdict="${verdict}" data-fb-item="${e(item)}">${label}</button>`;
    return `<details><summary class="hint">Rate these checks (${items.length})</summary><ul class="hint">` +
      items.map(([kind, item]) => `<li>${e(item)} ${btn(kind, item, 'correct', 'Right')} ${btn(kind, item, 'wrong', 'Wrong')}</li>`).join('') +
      '</ul></details>';
  }

  // S9.13.03: what the case does not establish, counted from stored records (no model involved).
  function uncertaintyHtml(items) {
    return (items || []).length ? `<h3>What is not established</h3><ul>${items.map(x => `<li>${e(x.statement)}</li>`).join('')}</ul>` : '';
  }

  function handoverHtml(r) {
    const refs = ids => (ids || []).map(id => `<sup class="mono">[${e(id)}]</sup>`).join(' ');
    const rows = (items, key) => items.length ? `<ul>${items.map(item => `<li>${e(item[key])} ${refs(item.evidence_ids)}</li>`).join('')}</ul>` : '<p class="hint">None recorded.</p>';
    return `<div class="an-summary"><p class="notice">Generated from stored case records only. No live blockchain lookup, attribution or risk decision is made.</p>` +
      `<h3>Recorded activity</h3>${rows(r.recorded_activity || [], 'activity')}` +
      `<h3>Open questions</h3>${rows(r.open_questions || [], 'question')}` +
      `<h3>Suggested next steps</h3>${rows(r.next_steps || [], 'action')}` + uncertaintyHtml(r.uncertainty) +
      `<details><summary>Evidence used (${(r.evidence || []).length})</summary><ol>${(r.evidence || []).map(item => `<li><b>${e(item.id)}</b> (${e(item.source)}): ${e(item.text)}</li>`).join('')}</ol></details>` +
      `<ul class="hint">${(r.limitations || []).map(x => `<li>${e(x)}</li>`).join('')}</ul></div>`;
  }

  async function status() {
    try { enabled = !!(await api('/api/v1/case-ai/status')).enabled; } catch (err) { enabled = false; }
    if (el('caiBox')) el('caiBox').classList.toggle('hidden', !enabled);
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('caiBox')) return;
    if (el('caseHandoverBox')) el('caseHandoverBox').addEventListener('click', async ev => {
      if (!ev.target.closest('#caseHandoverGo')) return;
      const button = el('caseHandoverGo');
      button.disabled = true;
      if (el('caseHandoverOut')) el('caseHandoverOut').textContent = 'Loading stored case records…';
      try {
        const result = await api(`/api/v1/case-ai/${encodeURIComponent(selectedCaseId)}/handover`);
        el('caseHandoverOut').innerHTML = handoverHtml(result);
      } catch (err) {
        el('caseHandoverOut').innerHTML = `<div class="message error">${e(err.message)}</div>`;
      } finally { button.disabled = false; }
    });
    el('caiBox').addEventListener('click', async ev => {
      if (ev.target.closest('#caiGo')) {
        const b = el('caiGo'); b.disabled = true; b.textContent = 'Drafting…';
        try { last = await api(`/api/v1/case-ai/${encodeURIComponent(selectedCaseId)}/summary`, {method: 'POST'}); el('caiOut').innerHTML = resultHtml(last); }
        catch (err) { el('caiOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
        finally { b.disabled = false; b.textContent = '✦ AI draft summary'; }
      } else if (ev.target.closest('[data-fb-kind]')) {
        const b = ev.target.closest('[data-fb-kind]');
        try {
          await api(`/api/v1/case-ai/${encodeURIComponent(selectedCaseId)}/feedback`, {method: 'POST',
            body: JSON.stringify({kind: b.dataset.fbKind, item: b.dataset.fbItem, verdict: b.dataset.fbVerdict})});
          b.parentElement.querySelectorAll('[data-fb-kind]').forEach(x => { x.disabled = true; });
          b.textContent = b.dataset.fbVerdict === 'correct' ? 'Marked right' : 'Marked wrong';
        } catch (err) { if (typeof notify === 'function') notify(err.message, 'error'); }
      } else if (ev.target.closest('#caiSave') && last && last.summary) {
        try {
          await api(`/api/v1/cases/${encodeURIComponent(selectedCaseId)}/findings`, {method: 'POST', body: JSON.stringify({kind: 'automated',
            body: `AI draft (${last.provider}, ${last.model}), reviewed by the analyst: ${last.summary}`})});
          if (typeof notify === 'function') notify('Saved as an Automated finding.', 'success');
          el('caiOut').innerHTML = '';
          if (typeof openCase === 'function') openCase(selectedCaseId);
        } catch (err) { if (typeof notify === 'function') notify(err.message, 'error'); }
      }
    });
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); status(); } }, 500);
  });
  globalThis.caseAiUx = {resultHtml, handoverHtml};
}());
