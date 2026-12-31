// AMLPro S7.23: reviews of stored risk scores. Investigators say whether a stored band fits its evidence; a disagreement needs a second person.
// The stored score is never changed here, and the shares are feedback, not calibration.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const VERDICT = {agree: 'Agrees', too_high: 'Too high', too_low: 'Too low'};
  const STATUS = {recorded: 'Recorded', awaiting_second_review: 'Waits for a second person', confirmed: 'Confirmed', rejected: 'Rejected'};

  function summaryHtml(s) {
    if (!s.versions.length) return '<p>No stored score has been reviewed yet. Open a saved assessment in the risk history of a wallet or transaction to review it.</p>';
    return `<div class="tablewrap">${table(['Kind', 'Model version', 'Reviews', 'Final judgements', 'Agree', 'Too high', 'Too low', 'Disagree', 'Waiting', 'Rejected'], s.versions.map(v => [
      e(v.scope), e(v.methodology_version), e(v.reviews), e(v.judged_assessments), e(v.agree), e(v.too_high), e(v.too_low),
      v.disagreement_percent == null ? `<span class="hint">${e(v.why_no_share || 'not shown')}</span>` : `${e(v.disagreement_percent)}%`, e(v.awaiting_second_review), e(v.rejected)]))}</div>`;
  }

  function itemHtml(r) {
    const proposal = r.verdict === 'agree' ? `agrees with ${e(r.stored_band)}` : `${e(VERDICT[r.verdict] || r.verdict)}: ${e(r.stored_band)} → ${e(r.proposed_band)}`;
    const decided = r.decided_by ? `<br><span class="hint">${e(STATUS[r.status] || r.status)} by ${e(r.decided_by)}: ${e(r.decision_note)}</span>` : '';
    const form = r.you_can_decide ? `<form class="formrow mt" data-rrv-id="${e(r.id)}"><input class="field" name="note" minlength="5" maxlength="1000" required placeholder="Why, on what evidence" aria-label="Reason for your decision" style="flex:1;min-width:200px"><button class="btn secondary" type="submit" value="confirmed">Confirm</button><button class="btn secondary" type="submit" value="rejected">Reject</button></form>` : '';
    return `<li class="mt"><b>${proposal}</b> <span class="badge">${e(STATUS[r.status] || r.status)}</span><br><span class="hint mono">${e(r.scope)} · ${e(r.methodology_version)} · assessment ${e(r.assessment_id)}</span><br>${e(r.reason)} <span class="hint">— ${e(r.reviewer)}</span>${decided}${form}</li>`;
  }

  const html = (summary, list) => `<p class="hint">${e(summary.note)}</p>${summaryHtml(summary)}<h4 class="mt">Latest reviews</h4>` +
    (list.items.length ? `<ul>${list.items.map(itemHtml).join('')}</ul>` : '<p class="hint">None yet.</p>') + (list.has_more ? '<p class="hint">Only the newest reviews are shown.</p>' : '');
  globalThis.riskReviewsUi = {html, summaryHtml, itemHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const at = $('rmCard');
    if (!at) return;
    at.insertAdjacentHTML('afterend', '<div class="card mt" id="rrvCard"><div class="sectionhead"><div><h2>Reviews of stored scores</h2><small>Where investigators and the model disagree, by model version. A disagreement counts only after a second person confirms it.</small></div><button class="btn secondary" type="button" id="rrvBtn">Show</button></div><div id="rrvOut" aria-live="polite"></div></div>');
    const out = $('rrvOut');
    async function load() {
      $('rrvBtn').disabled = true;
      try { out.innerHTML = html(...await Promise.all([api('/api/v1/risk-models/reviews/summary'), api('/api/v1/risk-models/reviews?limit=50')])); }
      catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { $('rrvBtn').disabled = false; }
    }
    $('rrvBtn').addEventListener('click', load);
    out.addEventListener('submit', async ev => {
      const f = ev.target.closest('[data-rrv-id]'); if (!f) return;
      ev.preventDefault();
      const decision = ev.submitter && ev.submitter.value;
      if (!decision) return;
      try { await api(`/api/v1/risk-models/reviews/${encodeURIComponent(f.dataset.rrvId)}/decision`, {method: 'POST', body: JSON.stringify({decision, note: f.elements.note.value.trim()})}); notify('Your decision is recorded', 'success'); load(); }
      catch (err) { notify(err.message, 'error'); }
    });
  });
})();
