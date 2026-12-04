// AMLPro: investigation playbooks page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let current = null;
  const list = items => '<ul style="margin:6px 0 10px 18px;padding:0">' + items.map(i => `<li>${e(i)}</li>`).join('') + '</ul>';

  async function loadList() {
    try {
      const d = await api('/api/v1/intel/playbooks');
      $('pbList').innerHTML = d.items.map(p => `<button class="btn secondary" type="button" data-pb="${e(p.id)}" style="text-align:left">` +
        `<b>${e(p.title)}</b><br><span class="hint">${e(p.objective)}</span></button>`).join('');
    } catch (err) { $('pbList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function show(id) {
    try {
      const p = await api('/api/v1/intel/playbooks/' + encodeURIComponent(id));
      current = p;
      $('pbDetail').innerHTML = `<h2 style="margin-top:0">${e(p.title)}</h2><p><b>Objective:</b> ${e(p.objective)}</p>` +
        `<p><b>Required information</b></p>${list(p.required_information)}` +
        `<p><b>Suggested workflow</b></p><ol style="margin:6px 0 10px 18px;padding:0">${p.workflow.map(w => `<li>${e(w)}</li>`).join('')}</ol>` +
        `<p><b>Relevant AMLPro tools:</b> ${e(p.relevant_tools.join(', '))}</p>` +
        `<p><b>Evidence checklist</b></p>${list(p.evidence_checklist)}` +
        `<p><b>Known limitations</b></p>${list(p.known_limitations)}` +
        `<p><b>Final findings section</b></p>${list(p.findings_template)}`;
      const cases = await api('/api/v1/cases?limit=200');
      const open = cases.items.filter(c => c.status !== 'closed');
      $('pbCase').innerHTML = open.length ? open.map(c => `<option value="${e(c.id)}">${e(c.id)} · ${e(c.title)}</option>`).join('')
        : '<option value="">No open cases — create one under Cases</option>';
      $('pbCaseRow').classList.remove('hidden');
      $('pbAdd').disabled = !open.length;
    } catch (err) { $('pbDetail').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function addToCase() {
    if (!current || !$('pbCase').value) return;
    try {
      await api(`/api/v1/intel/playbooks/${encodeURIComponent(current.id)}/cases/${encodeURIComponent($('pbCase').value)}`, {method: 'POST'});
      msg($('pbMessage'), `The ${current.title} checklist was added to case ${$('pbCase').value} as a note.`, 'success');
    } catch (err) { msg($('pbMessage'), err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('pbList').addEventListener('click', ev => { const b = ev.target.closest('[data-pb]'); if (b) show(b.dataset.pb); });
    $('pbAdd').addEventListener('click', addToCase);
    const onPage = () => { if ((location.hash || '').slice(1) === 'playbooks' && signedInUser) loadList(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
