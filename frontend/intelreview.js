// AMLPro: intelligence record history and the Super Admin review queue (Address labels page).
'use strict';
(function () {
  const e = s => escapeHtml(s);

  async function history(id) {
    try {
      const d = await api(`/api/v1/labels/records/${encodeURIComponent(id)}/history`);
      const r = d.record;
      $('lbHistory').classList.remove('hidden');
      $('lbHistory').innerHTML = `<h3 style="font-size:14px">${e(r.label)} <span class="hint mono">${e(r.network)}:${e(r.address)}</span></h3>` +
        table(['Field', 'Value'], [['Entity', r.entity], ['Category', r.category], ['Classification', r.classification], ['Verification status', r.review_status],
          ['Reviewed by', r.reviewed_by], ['Source', r.source], ['Source URL', r.source_url], ['Evidence reference', r.evidence_reference],
          ['First identified', r.first_identified], ['Effective date', r.effective_date], ['Last verified', r.last_reviewed], ['Removal date', r.removal_date],
          ['Relationship', r.relationship], ['Confidence', r.confidence], ['Analyst notes', r.analyst_notes]].map(([k, v]) => [e(k), e(v || '—')])) +
        '<p class="hint">Review history</p>' + table(['When', 'Action', 'By', 'Comment'], d.history.map(h => [e(fmtTime(h.at)), e(h.action), e(h.actor), e(h.comment || '—')]));
      $('lbHistory').scrollIntoView({behavior: 'smooth'});
    } catch (err) { notify(err.message, 'error'); }
  }

  async function loadQueue() {
    if (!(signedInUser && signedInUser.role === 'super_admin')) return;
    try {
      const d = await api('/api/v1/labels/review-queue');
      const opts = (typeof CLASSIFICATIONS !== 'undefined' ? CLASSIFICATIONS : []).map(c => `<option>${e(c)}</option>`).join('');
      $('lbQueue').innerHTML = table(['Submitted', 'By', 'Network / address', 'Record', 'Source', 'Decision'], d.items.map(r => [e(fmtTime(r.retrieved_at)), e(r.created_by),
        addrLink(r.network, r.address), `<b>${e(r.label)}</b><br>${e(r.category)} · ${e(r.classification)}${r.entity ? ' · ' + e(r.entity) : ''}<br><span class="hint">${e(r.analyst_notes || '')}</span>`,
        (r.source_url ? `<a class="link" href="${e(r.source_url)}" target="_blank" rel="noopener">${e(r.source)}</a>` : e(r.source)) + `<br><span class="hint">${e(r.evidence_reference || '')}</span>`,
        `<div class="grid" style="gap:6px"><select class="field" data-rqclass="${e(r.id)}"><option value="">Keep ${e(r.classification)}</option>${opts}</select>` +
        `<input class="field" data-rqcomment="${e(r.id)}" placeholder="Comment"><div class="formrow"><button class="btn" type="button" data-rq="${e(r.id)}" data-decision="approve">Approve</button>` +
        `<button class="btn secondary" type="button" data-rq="${e(r.id)}" data-decision="reject">Reject</button></div></div>`]));
    } catch (err) { $('lbQueue').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function decide(id, decision) {
    const cls = document.querySelector(`[data-rqclass="${CSS.escape(id)}"]`).value;
    const comment = document.querySelector(`[data-rqcomment="${CSS.escape(id)}"]`).value;
    try {
      await api(`/api/v1/labels/records/${encodeURIComponent(id)}/review`, {method: 'POST',
        body: JSON.stringify({decision, comment, ...(cls ? {classification: cls} : {})})});
      notify(decision === 'approve' ? 'Record approved' : 'Record rejected', 'success');
      loadQueue(); if (typeof loadLabels === 'function') loadLabels().catch(() => {});
    } catch (err) { notify(err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('lbTable').addEventListener('click', ev => { const b = ev.target.closest('[data-lbhist]'); if (b) history(b.dataset.lbhist); });
    $('lbQueue').addEventListener('click', ev => { const b = ev.target.closest('[data-rq]'); if (b) decide(b.dataset.rq, b.dataset.decision); });
    $('lbQueueRefresh').addEventListener('click', loadQueue);
    const onPage = () => { if ((location.hash || '').slice(1) === 'labels') loadQueue(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
