// AMLPro: evidence-gap guidance from the deterministic wallet assistant response.
'use strict';
(function () {
  const e = value => escapeHtml(String(value ?? ''));

  function renderState(state) {
    if (state === 'loading') return '<p class="hint">Loading evidence-gap guidance from the wallet profile…</p>';
    if (state === 'error') return '<div class="message error">The wallet profile request failed; evidence-gap guidance is unavailable. See the profile error above.</div>';
    return '<div class="message error">Evidence-gap guidance is unavailable.</div>';
  }

  function renderGuidance(assistant) {
    if (!assistant || typeof assistant !== 'object' || Array.isArray(assistant)) {
      return '<section aria-label="Evidence gaps and next steps"><h3 style="font-size:14px">Evidence gaps and next steps</h3>' +
        '<p class="hint">The assistant profile response was not supplied; capability is unavailable.</p></section>';
    }

    const hasGaps = Object.prototype.hasOwnProperty.call(assistant, 'evidence_gaps');
    const hasSteps = Object.prototype.hasOwnProperty.call(assistant, 'next_steps');
    const gapList = Array.isArray(assistant.evidence_gaps) ? assistant.evidence_gaps : null;
    const stepList = Array.isArray(assistant.next_steps) ? assistant.next_steps : null;
    const gaps = new Map();
    const returnedIds = new Set(gapList?.map(gap => gap?.id));
    const warnings = [];

    function uniqueRecords(records, label) {
      const seen = new Set(), duplicates = new Set();
      for (const record of records) {
        const id = record?.id;
        if (typeof id !== 'string' || !id.trim()) continue;
        if (seen.has(id)) duplicates.add(id);
        seen.add(id);
      }
      for (const id of duplicates) warnings.push('Duplicate ' + label + ' ID omitted: ' + id);
      return records.filter(record => !duplicates.has(record?.id));
    }

    if (!hasGaps) warnings.push('The API response did not include evidence_gaps; this backend response does not expose gap guidance.');
    else if (!gapList) warnings.push('The API returned evidence_gaps in an unsupported shape.');
    else {
      for (const gap of uniqueRecords(gapList, 'evidence gap')) {
        if (!gap || typeof gap !== 'object' || typeof gap.id !== 'string' || !gap.id.trim() ||
            typeof gap.missing !== 'string' || !gap.missing.trim() ||
            typeof gap.observed !== 'string' || !gap.observed.trim()) {
          warnings.push('An evidence gap was omitted because its stable ID or evidence description was unavailable.');
          continue;
        }
        gaps.set(gap.id, gap);
      }
    }

    if (!hasSteps) warnings.push('The API response did not include next_steps; this backend response does not expose linked suggestions.');
    else if (!stepList) warnings.push('The API returned next_steps in an unsupported shape.');

    const gapHtml = [];
    if (gapList && gapList.length === 0) {
      gapHtml.push('<p class="hint">No deterministic evidence gaps were returned by this assistant response.</p>');
    } else if (gaps.size) {
      gapHtml.push('<ul>' + [...gaps.values()].map(gap =>
        '<li><b>' + e(gap.id) + '</b> · Missing: ' + e(gap.missing) + ' · Observed: ' + e(gap.observed) + '</li>'
      ).join('') + '</ul>');
    } else if (gapList && gapList.length > 0) {
      gapHtml.push('<p class="hint">Evidence-gap details are unavailable because no unambiguous entries with required fields were returned.</p>');
    }

    const stepHtml = [];
    if (stepList && stepList.length === 0) {
      stepHtml.push('<p class="hint">No deterministic next steps were returned by this assistant response.</p>');
    } else if (stepList) {
      for (const step of uniqueRecords(stepList, 'next step')) {
        if (!step || typeof step !== 'object' || typeof step.id !== 'string' || !step.id.trim() ||
            typeof step.action !== 'string' || !step.action.trim() || !Array.isArray(step.evidence_gap_ids)) {
          warnings.push('A next step was omitted because its stable ID, action, or evidence-gap links were unavailable.');
          continue;
        }
        const ids = new Set(step.evidence_gap_ids);
        const valid = [...ids].filter(id => typeof id === 'string' && id.trim());
        if (valid.length !== ids.size) warnings.push('Invalid evidence-gap links omitted for step: ' + step.id);
        const known = valid.filter(id => gaps.has(id));
        const unknown = valid.filter(id => !gaps.has(id) && !returnedIds.has(id));
        const links = known.length
          ? '<p class="hint">Addresses evidence gap(s): ' + known.map(e).join(', ') + '</p>'
          : '<p class="hint">No linked evidence gap was returned for this step.</p>';
        const unresolved = unknown.length
          ? '<p class="hint">The API referenced gap ID(s) not present in evidence_gaps: ' + unknown.map(e).join(', ') + '.</p>'
          : '';
        stepHtml.push('<li><b>' + e(step.id) + '</b> · ' + e(step.action) + links + unresolved + '</li>');
      }
    }

    return '<section aria-label="Evidence gaps and next steps"><h3 style="font-size:14px">Evidence gaps and next steps</h3>' +
      warnings.map(warning => '<p class="message error">' + e(warning) + '</p>').join('') +
      '<div><b>Evidence gaps</b>' + gapHtml.join('') + '</div>' +
      '<div class="mt"><b>Investigator next steps</b>' +
        (stepHtml.length ? '<ol>' + stepHtml.join('') + '</ol>' :
          stepList && stepList.length ? '<p class="hint">No valid next-step records were returned.</p>' : '') +
      '</div>' +
      '<p class="hint">Deterministic suggestions only. They are not findings, attribution, risk scores, or proof that activity occurred.</p></section>';
  }

  function install() {
    const target = document.getElementById('wAssistant');
    if (!target) return;
    target.insertAdjacentHTML('afterend',
      '<div id="wAssistantEvidenceGaps" class="hint mt" aria-live="polite">' + renderState('loading') + '</div>');
    const panel = document.getElementById('wAssistantEvidenceGaps');
    if (!panel) return;

    const refresh = () => {
      let profile = null;
      try {
        profile = typeof W !== 'undefined' && W && W.profile ? W.profile : null;
      } catch (_) { profile = null; }
      panel.innerHTML = profile ? renderGuidance(profile.assistant) : renderState('loading');
    };
    const setLoading = () => { panel.innerHTML = renderState('loading'); };
    const message = document.getElementById('walletMessage');

    if (typeof MutationObserver === 'function') {
      const assistantObserver = new MutationObserver(refresh);
      assistantObserver.observe(target, {childList: true, subtree: true});
      if (message) {
        const messageObserver = new MutationObserver(() => {
          const text = String(message.textContent || '');
          // A hidden message keeps its last text ("Retrieving …"), so hidden is checked first.
          if (message.classList && message.classList.contains('hidden')) refresh();
          else if (message.classList && message.classList.contains('error')) panel.innerHTML = renderState('error');
          else if (/^Retrieving /.test(text)) setLoading();
        });
        messageObserver.observe(message, {childList: true, characterData: true, subtree: true, attributes: true});
      }
    }
    refresh();
  }

  globalThis.assistantEvidenceGapGuidance = {renderGuidance, renderState, install};
  if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', install, {once: true});
})();
