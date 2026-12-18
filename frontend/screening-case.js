// AMLPro S7.21.06: add a saved screening (address or transaction) to a case as evidence.
// The server copies the saved record; the browser only chooses the case and shows the answer.
'use strict';
(function () {
  const e = v => escapeHtml(String(v ?? ''));
  let mounted = 0;

  function optionsHtml(cases) {
    const open = (Array.isArray(cases) ? cases : []).filter(c => c && c.status !== 'closed');
    return open.length ? open.map(c => `<option value="${e(c.id)}">${e(c.title)} · ${e(c.id)}</option>`).join('')
      : '<option value="">No open cases you can edit. Create one under Cases.</option>';
  }

  async function mount(host, subject) {
    if (!host || !subject || !subject.screening_id || !['address', 'transaction'].includes(subject.kind)) return;
    const mine = ++mounted;
    host.innerHTML = `<div class="formrow"><span class="hint">${e(subject.title || 'Add this saved screening to a case')}</span>` +
      '<select class="field" data-scase-case aria-label="Case"><option value="">Loading cases…</option></select>' +
      '<button class="btn secondary sm" type="button" data-scase-add disabled>Add to case</button></div>' +
      '<div class="message hidden" data-scase-msg role="status"></div>';
    const select = host.querySelector('[data-scase-case]'), button = host.querySelector('[data-scase-add]'),
      msg = host.querySelector('[data-scase-msg]');
    const say = (text, kind) => { msg.textContent = text; msg.className = `message ${kind}`; };
    globalThis.screeningReport?.mount(host, subject);
    try {
      const cases = await api('/api/v1/cases?limit=200');
      if (mine !== mounted) return;
      select.innerHTML = optionsHtml(cases && cases.items);
      button.disabled = !select.value;
    } catch (err) {
      if (mine !== mounted) return;
      select.innerHTML = '<option value="">Cases could not be loaded</option>';
      button.disabled = true;
      say(err.message, 'error');
      return;
    }
    button.addEventListener('click', async () => {
      const caseId = select.value;
      if (!caseId || button.disabled) return;
      button.disabled = true;
      try {
        const item = await api('/api/v1/intel/screen/case-evidence', {method: 'POST',
          body: JSON.stringify({kind: subject.kind, screening_id: subject.screening_id, case_id: caseId})});
        say(`Added to case ${caseId} as evidence: ${item.label}. The entry keeps the screening time, sources and limits.`, 'success');
      } catch (err) {
        say(err.message, 'error');
      } finally {
        button.disabled = !select.value;
      }
    });
  }

  globalThis.screeningCase = {mount, optionsHtml};
})();
