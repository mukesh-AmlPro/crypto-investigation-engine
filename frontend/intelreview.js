// AMLPro: intelligence record history and the Super Admin review queue (Address labels page).
'use strict';
(function () {
  const e = s => escapeHtml(s);

  const isSuperAdmin = () => signedInUser?.role === 'super_admin';
  let historyRequest = 0;

  async function history(id) {
    const request = ++historyRequest;
    try {
      const d = await api(`/api/v1/labels/records/${encodeURIComponent(id)}/history`);
      if (request !== historyRequest) return;
      const r = d.record;
      $('lbHistory').classList.remove('hidden');
      $('lbHistory').innerHTML = `<h3 style="font-size:14px">${e(r.label)} <span class="hint mono">${e(r.network)}:${e(r.address)}</span></h3>` +
        table(['Field', 'Value'], [['Entity', r.entity], ['Category', r.category], ['Classification', r.classification], ['Verification status', r.review_status],
          ['Reviewed by', r.reviewed_by], ['Source', r.source], ['Source URL', r.source_url], ['Evidence reference', r.evidence_reference],
          ['First identified', r.first_identified], ['Effective date', r.effective_date], ['Last verified', r.last_reviewed], ['Removal date', r.removal_date],
          ['Relationship', r.relationship], ['Confidence', r.confidence], ['Analyst notes', r.analyst_notes]].map(([k, v]) => [e(k), e(v || '—')])) +
        '<p class="hint">Review history</p>' + table(['When', 'Action', 'By', 'Comment'], d.history.map(h => [e(fmtTime(h.at)), e(h.action), e(h.actor), e(h.comment || '—')]));
      if (isSuperAdmin() && r.review_status === 'approved' && r.active && !r.removal_date) {
        $('lbHistory').insertAdjacentHTML('beforeend', `<form class="mt" data-withdraw-label="${e(id)}">
          <label class="hint">Reason for withdrawing this label
            <textarea class="field" name="reason" maxlength="2000" required></textarea>
          </label>
          <p class="hint">Withdrawal removes the label from active screening while preserving its review history.</p>
          <button class="btn secondary" type="submit">Withdraw label</button>
        </form>`);
      }
      $('lbHistory').scrollIntoView({behavior: 'smooth'});
    } catch (err) { notify(err.message, 'error'); }
  }

  async function withdraw(form) {
    if (!isSuperAdmin()) return;
    const reason = form.elements.namedItem('reason');
    const comment = reason.value.trim();
    if (!comment) {
      notify('Enter a reason for withdrawing this label', 'error');
      reason.focus();
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    if (button.disabled) return;
    button.disabled = true;
    const request = historyRequest;
    const id = form.dataset.withdrawLabel;
    try {
      await api(`/api/v1/labels/records/${encodeURIComponent(id)}/review`, {
        method: 'POST', body: JSON.stringify({decision: 'reject', comment})
      });
      notify('Label withdrawn', 'success');
      if (request === historyRequest) await history(id);
      if (typeof loadLabels === 'function') await loadLabels();
    } catch (err) {
      notify(err.message, 'error');
    } finally {
      button.disabled = false;
    }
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

  async function loadReports() {
    if (!(signedInUser && signedInUser.role === 'super_admin')) return;
    try {
      const d = await api('/api/v1/admin/scam-reports?status=' + $('srStatus').value);
      const opts = (typeof CLASSIFICATIONS !== 'undefined' ? CLASSIFICATIONS : []).filter(c => c !== 'USER-ADDED NOTE').map(c => `<option ${c === 'UNVERIFIED' ? 'selected' : ''}>${e(c)}</option>`).join('');
      $('srTable').innerHTML = table(['Reference / received', 'Network / address', 'Report', 'Contact', 'Status / review'], d.items.map(r => [
        `<span class="mono">${e(r.id)}</span><br><span class="hint">${e(fmtTime(r.created_at))}</span>`,
        addrLink(r.network, r.address, r.address) + (r.tx_hash ? `<br>${txLink(r.network, r.tx_hash)}` : ''),
        `<b>${e(r.scam_type)}</b>${r.amount_lost ? ' · lost ' + e(r.amount_lost) : ''}<br>${e(r.description)}` + (r.evidence_urls ? `<br><span class="hint">Evidence: ${e(r.evidence_urls)}</span>` : ''),
        e(r.contact || '—'),
        r.status === 'unverified' ? `<div class="grid" style="gap:6px"><label class="hint"><input type="checkbox" data-srrec="${e(r.id)}"> Create intelligence record as</label>` +
          `<select class="field" data-srclass="${e(r.id)}">${opts}</select><input class="field" data-srnote="${e(r.id)}" placeholder="Review note">` +
          `<div class="formrow"><button class="btn" type="button" data-sr="${e(r.id)}" data-decision="accept">Accept</button><button class="btn secondary" type="button" data-sr="${e(r.id)}" data-decision="reject">Reject</button></div></div>`
          : `${e(r.status)} by ${e(r.reviewed_by)}<br><span class="hint">${e(fmtTime(r.reviewed_at))} ${e(r.review_note || '')}${r.label_id ? ' · record created' : ''}</span>`]));
    } catch (err) { $('srTable').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function reviewReport(id, decision) {
    const q = sel => document.querySelector(`[${sel}="${CSS.escape(id)}"]`);
    try {
      await api(`/api/v1/admin/scam-reports/${encodeURIComponent(id)}/review`, {method: 'POST', body: JSON.stringify({decision,
        create_record: decision === 'accept' && q('data-srrec').checked, classification: q('data-srclass').value, note: q('data-srnote').value})});
      notify(decision === 'accept' ? 'Report accepted' : 'Report rejected', 'success'); loadReports();
    } catch (err) { notify(err.message, 'error'); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('srTable').addEventListener('click', ev => { const b = ev.target.closest('[data-sr]'); if (b) reviewReport(b.dataset.sr, b.dataset.decision); });
    $('srStatus').addEventListener('change', loadReports);
    $('lbTable').addEventListener('click', ev => { const b = ev.target.closest('[data-lbhist]'); if (b) history(b.dataset.lbhist); });
    $('lbHistory').addEventListener('submit', ev => {
      if (!ev.target.matches('[data-withdraw-label]')) return;
      ev.preventDefault();
      withdraw(ev.target);
    });
    $('lbQueue').addEventListener('click', ev => { const b = ev.target.closest('[data-rq]'); if (b) decide(b.dataset.rq, b.dataset.decision); });
    $('lbQueueRefresh').addEventListener('click', loadQueue);
    const onPage = () => { if ((location.hash || '').slice(1) === 'labels') { loadQueue(); loadReports(); } };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
