// AMLPro: analyst review of rules-based assistant findings inside a case (Phase B A18).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const base = () => `/api/v1/cases/${encodeURIComponent(selectedCaseId)}/assistant/runs`;
  let canEdit = true;

  function findingHtml(run, f) {
    const ev = Object.fromEntries((run.evidence || []).map(x => [x.id, x]));
    const cites = f.evidence_ids.map(id => { const x = ev[id]; return x ? `${e(id)} ${txLink(x.network, x.tx_hash)} <span class="hint">${e(x.source)}</span>` : e(id); }).join('<br>');
    const review = f.review
      ? `<span class="tag">${e(f.review.decision.toUpperCase())}</span> <span class="hint">${e(f.review.by)} · ${e(fmtTime(f.review.at))}${f.review.reason ? ' · ' + e(f.review.reason) : ''}</span>`
      : (canEdit && run.status !== 'provider_failure'
        ? `<label class="hint"><input type="radio" name="ca-${e(f.id)}" value="accept" data-ca-finding="${e(f.id)}"> Accept</label>
           <label class="hint"><input type="radio" name="ca-${e(f.id)}" value="reject" data-ca-finding="${e(f.id)}"> Reject</label>
           <input class="field" data-ca-reason="${e(f.id)}" placeholder="Reason (required to reject)" maxlength="1000" aria-label="Rejection reason for ${e(f.title)}">`
        : '<span class="hint">Not reviewed</span>');
    return [`<strong>${e(f.title)}</strong><br><span class="hint">${e(f.why)}</span><br><span class="hint">Rule: ${e(f.rule)}</span>`,
      `${e(f.confidence)}<br><span class="hint">${e(f.confidence_basis)}</span>`,
      (f.alternative_explanations.length ? e(f.alternative_explanations.join('; ')) : '—') +
        (f.data_gaps.length ? `<br><span class="hint">Gaps: ${e(f.data_gaps.join('; '))}</span>` : ''),
      cites, review];
  }

  function runHtml(run) {
    const pending = run.findings.some(f => !f.review);
    const head = `<p class="hint">Run <span class="mono">${e(run.id)}</span> · ${e(run.network)}:<span class="mono">${e(run.address)}</span> · ${e(run.created_by)} · ${e(fmtTime(run.created_at))}<br>
      ${e(run.engine)} · data retrieved ${e(fmtTime(run.retrieved_at))} · transfers analysed ${e(run.coverage.transfers_analysed ?? '—')}${run.coverage.complete_history ? '' : ' (sample, not full history)'} · result SHA-256 <span class="mono">${e(run.result_sha256.slice(0, 16))}…</span></p>`;
    if (run.status === 'provider_failure') return `<div class="card mt">${head}<div class="message error">${e(run.status_note)}</div></div>`;
    const withheld = run.withheld.length ? `<p class="hint">${run.withheld.length} statement(s) withheld because their evidence was missing: ${e(run.withheld.map(w => w.title).join('; '))}</p>` : '';
    if (!run.findings.length) return `<div class="card mt">${head}<div class="message">${e(run.status_note || 'No indicators were triggered in the retrieved sample. This is not a clean result for the wallet.')}</div>${withheld}</div>`;
    return `<div class="card mt" data-ca-run="${e(run.id)}">${head}<div class="tablewrap">${table(['Finding', 'Confidence', 'Alternatives / gaps', 'Evidence', 'Analyst review'], run.findings.map(f => findingHtml(run, f)))}</div>${withheld}
      ${pending && canEdit ? `<div class="formrow mt"><button class="btn" type="button" data-ca-save="${e(run.id)}">Save review</button></div>` : ''}</div>`;
  }

  async function load(id) {
    try {
      const [c, links, runs] = await Promise.all([api('/api/v1/cases/' + encodeURIComponent(id)), api(`/api/v1/cases/${encodeURIComponent(id)}/links`),
        api(`/api/v1/cases/${encodeURIComponent(id)}/assistant/runs`)]);
      if (selectedCaseId !== id) return;
      canEdit = c.can_edit !== false;
      const wallets = [];
      if (c.subject_address && c.network) wallets.push([c.network, c.subject_address.trim()]);
      for (const l of links.items) if (l.kind === 'wallet' && !wallets.some(w => w[0] === l.network && w[1].toLowerCase() === l.reference.toLowerCase())) wallets.push([l.network, l.reference]);
      $('caWallet').innerHTML = wallets.length ? wallets.map(([n, a]) => `<option value="${e(n)}|${e(a)}">${e(netName(n))} · ${e(a)}</option>`).join('')
        : '<option value="">Link a wallet to the case first</option>';
      $('caWallet').disabled = !canEdit || !wallets.length;
      $('caRun').disabled = !canEdit || !wallets.length;
      $('caOut').innerHTML = runs.items.length ? runs.items.map(runHtml).join('') : '<div class="empty">The assistant has not been run in this case.</div>';
    } catch (err) { $('caOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function save(runId) {
    const box = document.querySelector(`[data-ca-run="${CSS.escape(runId)}"]`);
    const accept = [], reject = [];
    for (const r of box.querySelectorAll('input[type=radio]:checked')) {
      const id = r.dataset.caFinding;
      if (r.value === 'accept') accept.push(id);
      else reject.push({id, reason: box.querySelector(`[data-ca-reason="${CSS.escape(id)}"]`).value.trim()});
    }
    if (!accept.length && !reject.length) { notify('Choose Accept or Reject for at least one finding', 'error'); return; }
    if (reject.some(r => r.reason.length < 5)) { notify('Give a reason (5+ characters) for each rejected finding', 'error'); return; }
    try {
      const r = await api(`${base()}/${encodeURIComponent(runId)}/review`, {method: 'POST', body: JSON.stringify({accept, reject})});
      notify(`Review saved: ${r.notes_added} finding(s) added to the case, ${r.evidence_added} evidence reference(s) added`, 'success');
      await openCase(selectedCaseId);
    } catch (err) { notify(err.message, 'error'); }
  }

  globalThis.caseAssistant = {runHtml, load, save};

  document.addEventListener('DOMContentLoaded', () => {
    if (!$('caForm')) return;
    const original = openCase;
    openCase = async function (id) { await original(id); if (selectedCaseId) await load(selectedCaseId); };
    $('caForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const [network, address] = $('caWallet').value.split('|');
      if (!network || !address) return;
      $('caRun').disabled = true; $('caRun').textContent = 'Running…';
      try {
        await api(base(), {method: 'POST', body: JSON.stringify({network, address})});
        notify('Assistant run stored. Review the findings below.', 'success');
        await load(selectedCaseId);
      } catch (err) { notify(err.message, 'error'); }
      finally { $('caRun').textContent = 'Run assistant'; $('caRun').disabled = !canEdit; }
    });
    $('caOut').addEventListener('click', ev => { const b = ev.target.closest('[data-ca-save]'); if (b) save(b.dataset.caSave); });
  });
})();
