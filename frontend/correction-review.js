// AMLPro S12.11: the Super Admin reviews "Report incorrect attribution" submissions in the Control centre.
// The API (GET /api/v1/admin/attribution-corrections, POST .../{ref}/review) existed; there was no screen for it.
// A decision changes no label by itself: accepting only links the labels to correct in Address intelligence.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const STATUSES = ['new', 'accepted', 'rejected', 'all'];

  function correctionsHtml(d, status) {
    const items = (d && d.items) || [];
    const pick = '<div class="formrow"><label for="corStatus">Show</label><select class="field" id="corStatus">' +
      STATUSES.map(s => `<option value="${s}"${s === status ? ' selected' : ''}>${s === 'new' ? 'Waiting for review' : s[0].toUpperCase() + s.slice(1)}</option>`).join('') +
      '</select></div>';
    if (!items.length) return pick + `<p class="hint">${status === 'new' ? 'No report is waiting for review.' : 'No report in this list.'}</p>`;
    return pick + items.map(r => {
      const labels = (r.current_labels || []).map(l => `${e(l.label)} (${e(l.classification)}, ${e(l.source)})`).join('; ') || 'none';
      const decided = r.status !== 'new';
      return `<section class="card mt" aria-label="Correction report ${e(r.id)}">` +
        `<p><b class="mono">${e(r.id)}</b> <span class="badge ${decided ? (r.status === 'accepted' ? 'b-ok' : '') : 'b-warn'}">${e(r.status)}</span> <span class="hint">${e(fmtTime(r.created_at))}</span></p>` +
        `<p>${e(r.network)} <span class="mono">${e(r.address)}</span></p>` +
        `<p class="hint">Label shown to the reporter: ${e(r.shown_label || 'not given')}. Current labels: ${labels}</p>` +
        `<p><b>Reason:</b> ${e(r.reason)}. ${e(r.explanation)}</p>` +
        (r.evidence_urls ? `<p class="hint">Evidence the reporter named (not opened by AMLPro): ${e(r.evidence_urls)}</p>` : '') +
        (decided ? `<p class="hint">Reviewed by ${e(r.reviewed_by)} ${e(fmtTime(r.reviewed_at))}${r.review_note ? ': ' + e(r.review_note) : ''}.</p>` :
          `<div class="formrow"><input class="field" maxlength="2000" data-cor-note="${e(r.id)}" placeholder="Note for the record" aria-label="Review note for ${e(r.id)}">` +
          `<button class="btn secondary" type="button" data-cor-decide="accept" data-cor-ref="${e(r.id)}">Accept</button>` +
          `<button class="btn secondary" type="button" data-cor-decide="reject" data-cor-ref="${e(r.id)}">Reject</button></div>`) +
        '</section>';
    }).join('') + '<p class="hint">Accepting changes no label by itself: correct or withdraw the linked labels in Address intelligence. Every decision is audited.</p>';
  }

  let status = 'new';
  async function load() {
    const box = document.getElementById('corReview');
    if (!box) return;
    try { box.innerHTML = correctionsHtml(await api('/api/v1/admin/attribution-corrections?status=' + encodeURIComponent(status)), status); }
    catch (err) { box.innerHTML = '<div class="message error">' + e(err.message) + '</div>'; }
  }

  async function act(ev) {
    const button = ev.target.closest('[data-cor-decide]');
    if (!button) return;
    const ref = button.dataset.corRef, note = document.querySelector('[data-cor-note="' + CSS.escape(ref) + '"]');
    button.disabled = true;
    try {
      const r = await api('/api/v1/admin/attribution-corrections/' + encodeURIComponent(ref) + '/review',
        {method: 'POST', body: JSON.stringify({decision: button.dataset.corDecide, note: note ? note.value.trim() : ''})});
      notify(`Report ${ref} ${r.status}. ${r.next_step || ''}`.trim(), 'success');
      await load();
    } catch (err) { notify(err.message, 'error'); button.disabled = false; }
  }

  function mount() {
    const plans = document.getElementById('ccPlans');
    if (!plans || document.getElementById('corReview')) return;
    (plans.closest('.card') || plans).insertAdjacentHTML('afterend',
      '<div class="card mt"><div class="sectionhead"><div><h2>Attribution correction reports</h2><small>From the public "Report incorrect attribution" form</small></div>' +
      '<button class="btn secondary" type="button" id="corRefresh">Refresh</button></div><div id="corReview" aria-live="polite"></div></div>');
    document.getElementById('corReview').addEventListener('click', act);
    document.getElementById('corReview').addEventListener('change', ev => { if (ev.target.id === 'corStatus') { status = ev.target.value; load(); } });
    document.getElementById('corRefresh').addEventListener('click', load);
  }

  const user = () => (typeof signedInUser !== 'undefined' ? signedInUser : null);   // declared by app.js
  document.addEventListener('DOMContentLoaded', () => {
    const onPage = () => {
      const u = user();
      if ((location.hash || '').slice(1) !== 'control' || !u || u.role !== 'super_admin') return;
      mount(); load();
    };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (user()) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.correctionsHtml = correctionsHtml;
})();
