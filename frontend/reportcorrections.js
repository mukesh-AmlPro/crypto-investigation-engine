// AMLPro S13.5: messages about earlier public reports, for the Super Admin.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const row = m => [`<span class="mono">${e(m.id)}</span><br><span class="hint">${e(fmtTime(m.created_at))}</span>`, `<b>${e(m.wish_text)}</b><br><span style="overflow-wrap:anywhere">${e(m.explanation)}</span>${m.contact ? `<br><span class="hint">Contact: ${e(m.contact)}</span>` : ''}`,
    m.report ? `<span class="mono">${e(m.report.id)}</span>, ${e(m.report.status)}<br><span class="hint" style="overflow-wrap:anywhere">${e(m.report.scam_type)}, ${e(m.report.network)} ${e(m.report.address)}${m.report.label_id ? '. A label was made from it.' : ''}</span>` : `No report has the reference <span class="mono">${e(m.report_ref)}</span>.`,
    m.status !== 'new' ? `${e(m.status)} by ${e(m.reviewed_by)}<br><span class="hint">${e(m.review_note)}</span>` : `<form class="grid" style="gap:6px" data-rco="${e(m.id)}"><input class="field" name="note" required minlength="5" maxlength="2000" placeholder="Reason" aria-label="Reason">` +
      (m.report && m.report.status !== 'rejected' ? '<label class="hint"><input type="checkbox" name="refuse"> Set the report to refused</label>' : '') + '<div class="formrow"><button class="btn secondary sm" type="submit" name="decision" value="accept">Accept message</button><button class="btn secondary sm" type="submit" name="decision" value="reject">Refuse message</button></div></form>'];
  const listHtml = d => (d.items.length ? `<div class="tablewrap">${table(['Message', 'Wish', 'Report', 'Review'], d.items.map(row))}</div>` : '<p>No message is waiting.</p>') + `<p class="hint">${e(d.note)}</p>`;
  globalThis.reportCorrectionsUi = {listHtml};
  document.addEventListener('DOMContentLoaded', () => {
    const card = $('srCard');
    if (!card) return;
    card.insertAdjacentHTML('beforeend', '<h3 class="mt" style="font-size:14px">Messages about earlier reports</h3><div id="rcoOut" aria-live="polite"></div>');
    const load = async () => {
      if (!signedInUser || signedInUser.role !== 'super_admin' || (location.hash || '').slice(1) !== 'labels') return;
      try { $('rcoOut').innerHTML = listHtml(await api('/api/v1/admin/scam-reports/corrections')); } catch (err) { $('rcoOut').innerHTML = `<div class="message error">The messages could not be loaded, so it is unknown whether any are waiting. ${e(err.message)}</div>`; }
    };
    window.addEventListener('hashchange', load);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); load(); } }, 500);
    $('rcoOut').addEventListener('submit', async ev => {
      const f = ev.target.closest('[data-rco]');
      if (!f) return;
      ev.preventDefault();
      const decision = ev.submitter ? ev.submitter.value : 'reject';
      try {
        const d = await api(`/api/v1/admin/scam-reports/corrections/${encodeURIComponent(f.dataset.rco)}/review`, {method: 'POST', body: JSON.stringify({decision, note: f.elements.note.value, refuse_report: decision === 'accept' && !!(f.elements.refuse && f.elements.refuse.checked)})});
        notify(d.next_step || 'Saved.', 'success'); load();
      } catch (err) { notify(err.message, 'error'); }
    });
  });
})();
