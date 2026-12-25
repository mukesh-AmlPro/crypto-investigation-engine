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

  const CASE_EVENT_LABELS = {
    case_created: 'Case created', case_updated: 'Case updated', reviewer_changed: 'Reviewer changed',
    decision_recorded: 'Analyst decision recorded', evidence_file_uploaded: 'Evidence file uploaded', evidence_file_redacted_copy: 'Redacted copy saved as evidence',
    evidence_file_deleted: 'Evidence file deleted', evidence_legal_hold_changed: 'Evidence legal hold changed',
    evidence_verified: 'Evidence verification recorded', assistant_run: 'Assistant run recorded',
    assistant_review: 'Assistant finding reviewed'
  };
  const OMIT_DUPLICATE_CASE_EVENTS = new Set(['note_added', 'finding_added', 'evidence_added', 'link_added',
    'assistant_run', 'assistant_review', 'evidence_file_uploaded']);

  function caseTimelineItems(caseData, linksData, runsData, alerts) {
    const items = [];
    const push = (kind, title, at, actor, provenance, detail) => {
      const epoch = typeof at === 'string' && /^\d{4}-\d{2}-\d{2}(?:T|$)/.test(at) && Number.isFinite(Date.parse(at))
        ? Date.parse(at) : null;
      items.push({kind, title: String(title || kind), at: typeof at === 'string' ? at : null,
        epoch, actor: String(actor || ''), provenance: String(provenance || 'Source not specified'),
        detail: String(detail || '')});
    };
    const c = caseData && typeof caseData === 'object' ? caseData : {};
    for (const event of Array.isArray(c.events) ? c.events : []) {
      const type = String(event.event_type || 'case_event');
      if (OMIT_DUPLICATE_CASE_EVENTS.has(type)) continue;
      const d = event.details && typeof event.details === 'object' ? event.details : {};
      let detail = '';
      if (type === 'decision_recorded') detail = 'Decision: ' + String(d.decision || 'value unavailable');
      else if (type === 'case_updated' && Array.isArray(d.changed_fields)) detail = 'Changed fields: ' + d.changed_fields.join(', ');
      else if (type === 'reviewer_changed') detail = 'Reviewer assignment changed; email values are not included in this event.';
      else if (type === 'case_created' && d.from_alert) detail = 'Created from monitoring alert ' + String(d.from_alert);
      else if (d.kind) detail = 'Record type: ' + String(d.kind);
      else if (type === 'evidence_file_deleted') detail = 'Evidence file availability changed; refer to the evidence vault record.';
      push('Case action', CASE_EVENT_LABELS[type] || ('Case action · ' + type), event.created_at, event.actor,
        'Case activity API · case_events', detail);
    }
    for (const note of Array.isArray(c.notes) ? c.notes : []) {
      const kind = String(note.kind || 'note');
      const labels = {note: 'Analyst note', fact: 'Finding · Verified fact', automated: 'Finding · Automated',
        unverified: 'Finding · Source-backed, unverified', hypothesis: 'Finding · Hypothesis', conclusion: 'Finding · Analyst conclusion'};
      push(kind === 'note' ? 'Analyst note' : 'Finding', labels[kind] || ('Finding · ' + kind),
        note.created_at, note.author, 'Case notes API · case_notes',
        String(note.body || '').slice(0, 360) + (String(note.body || '').length > 360 ? '… (truncated)' : ''));
    }
    for (const evidence of Array.isArray(c.evidence) ? c.evidence : []) {
      const evidenceType = String(evidence.evidence_type || 'unspecified');
      const external = /osint|url|domain|website/i.test(evidenceType);
      push(external ? 'External evidence reference' : 'Evidence reference',
        (external ? 'External/OSINT reference attached' : 'Evidence reference attached') + ' · ' + evidenceType,
        evidence.created_at, evidence.created_by, 'Case evidence API · case_evidence',
        String(evidence.label || 'Label unavailable') + ' · timestamp is when this reference was added to the case; source-event time is not supplied.');
    }
    for (const file of Array.isArray(c.evidence_files) ? c.evidence_files : []) {
      push('Evidence file', 'Evidence file uploaded · ' + String(file.original_filename || 'name unavailable'),
        file.uploaded_at, file.uploaded_by, 'Evidence vault API',
        'SHA-256 ' + String(file.sha256 || 'unavailable') + (file.available === false ? ' · file unavailable' : ''));
    }
    for (const link of Array.isArray(linksData && linksData.items) ? linksData.items : []) {
      const kind = String(link.kind || 'reference');
      const labels = {transaction: 'Transaction reference linked', wallet: 'Wallet linked', investigation: 'Saved investigation linked'};
      const ref = String(link.reference || 'Reference unavailable');
      const shortRef = ref.length > 24 ? ref.slice(0, 12) + '…' + ref.slice(-8) : ref;
      push(kind === 'transaction' ? 'Chain reference' : 'Case link', labels[kind] || ('Case link · ' + kind),
        link.added_at, link.added_by, 'Case links API · case_links',
        (String(link.network || 'Network unavailable')) + ' · ' + shortRef +
          (kind === 'transaction' ? ' · this timestamp is when the reference was linked; chain occurrence time is unavailable here.' : ' · added-to-case time.'));
    }
    for (const item of Array.isArray(alerts) ? alerts : []) {
      if (!item || item.unavailable || !item.alert) {
        push('Monitoring alert', 'Linked alert details unavailable', null, '',
          'Case activity alert reference', 'Alert record could not be retrieved under the current session; no details are inferred.');
        continue;
      }
      const a = item.alert;
      const d = a.details && typeof a.details === 'object' ? a.details : {};
      push('Monitoring alert', 'Alert raised · ' + String(a.severity || 'severity unavailable') + ' · ' + String(a.title || 'title unavailable'),
        a.created_at, '', 'Monitoring alerts API · monitor_alerts',
        String(a.network || 'Network unavailable') + ' · ' + String(a.tx_hash || 'transaction unavailable') +
          ' · alert type ' + String(a.alert_type || 'unavailable'));
      if (d.timestamp) push('Chain event evidence', 'Provider-reported transfer timestamp linked by alert',
        d.timestamp, '', 'Monitoring alert details · provider source ' + String(d.source || 'unavailable'),
        String(a.network || 'Network unavailable') + ' · transaction ' + String(a.tx_hash || 'unavailable') +
          ' · alert ' + String(a.id || item.id || 'unavailable'));
    }
    for (const run of Array.isArray(runsData && runsData.items) ? runsData.items : []) {
      push('Assistant run', 'Rules-based assistant run · ' + String(run.status || 'status unavailable'),
        run.created_at, run.created_by, 'Case assistant runs API · case_assistant_runs',
        String(run.network || 'Network unavailable') + ':' + String(run.address || 'address unavailable') +
          ' · result SHA-256 ' + String(run.result_sha256 || 'unavailable').slice(0, 16));
      for (const finding of Array.isArray(run.findings) ? run.findings : []) {
        const review = finding.review && typeof finding.review === 'object' ? finding.review : null;
        const decision = review ? String(review.decision || 'reviewed') : 'awaiting analyst review';
        push('Assistant finding proposal', 'Assistant finding · ' + decision + ' · ' + String(finding.title || 'title unavailable'),
          review && review.at ? review.at : run.created_at, review && review.by ? review.by : run.created_by,
          'Case assistant runs API · finding from ' + String(run.id || 'run ID unavailable'),
          review && review.reason ? 'Review reason: ' + String(review.reason).slice(0, 300) :
            'Rules-based proposal; not a verified fact. ' + (review ? 'Review decision is recorded.' : 'No analyst review timestamp is present.'));
      }
    }
    return items.map((item, index) => ({...item, ordinal: index})).sort((a, b) => {
      if (a.epoch == null) return b.epoch == null ? a.ordinal - b.ordinal : 1;
      if (b.epoch == null) return -1;
      return a.epoch - b.epoch || a.ordinal - b.ordinal;
    });
  }

  function caseTimelineHtml(items, sourceStatus = {}) {
    const records = Array.isArray(items) ? items : [];
    const notices = [
      'Only case-linked records returned by these APIs are shown. OSINT lookup results are not persisted in the case response; typed external references show their added-to-case time only.',
      'Transaction references use the case-link timestamp, not a chain occurrence time. A chain timestamp appears only when returned in linked alert details.',
      'Records without a valid timestamp are listed after dated records with ordering marked unknown.'
    ];
    if (sourceStatus.linksUnavailable) notices.push('Case links are temporarily unavailable.');
    if (sourceStatus.runsUnavailable) notices.push('Assistant run history is temporarily unavailable.');
    if (sourceStatus.alertsUnavailable) notices.push('One or more linked alert records could not be retrieved.');
    const rendered = records.map(item => {
      const time = item.epoch == null ? 'Timestamp unavailable · ordering unknown' : fmtTime(item.at);
      return '<li class="case-timeline-item"><div><b>' + e(item.title) + '</b><br>' +
        '<span class="hint">' + e(item.kind) + ' · ' + e(time) + (item.actor ? ' · ' + e(item.actor) : '') + '</span></div>' +
        (item.detail ? '<p>' + e(item.detail) + '</p>' : '') +
        '<small class="hint">Provenance: ' + e(item.provenance) + '</small></li>';
    }).join('');
    return '<div class="case-timeline-notes">' + notices.map(note => '<p class="hint">' + e(note) + '</p>').join('') + '</div>' +
      (rendered ? '<ol class="case-timeline">' + rendered + '</ol>' : '<p class="empty">No case-linked timeline records were returned.</p>');
  }

  function ensureCaseTimelinePanel() {
    let target = $('caseTimelineContent');
    if (target) return target;
    const anchor = $('caseEvents');
    if (!anchor || typeof anchor.insertAdjacentHTML !== 'function') return null;
    anchor.insertAdjacentHTML('beforebegin', '<div class="card mt" id="caseTimelineCard"><div class="sectionhead"><h2>Unified case timeline</h2></div><div id="caseTimelineContent" aria-live="polite">Loading case timeline…</div></div>');
    return $('caseTimelineContent');
  }

  async function load(id) {
    const timeline = ensureCaseTimelinePanel();
    if (timeline) timeline.textContent = 'Loading case timeline…';
    try {
      const c = await api('/api/v1/cases/' + encodeURIComponent(id));
      if (selectedCaseId !== id) return;
      const [linksResult, runsResult] = await Promise.allSettled([
        api('/api/v1/cases/' + encodeURIComponent(id) + '/links'),
        api('/api/v1/cases/' + encodeURIComponent(id) + '/assistant/runs')
      ]);
      const linksUnavailable = linksResult.status !== 'fulfilled';
      const runsUnavailable = runsResult.status !== 'fulfilled';
      const links = linksUnavailable ? {items: []} : linksResult.value;
      const runs = runsUnavailable ? {items: []} : runsResult.value;
      const alertIds = [...new Set((Array.isArray(c.events) ? c.events : [])
        .map(event => event && event.details && event.details.from_alert)
        .filter(value => typeof value === 'string' && value.length > 0))];
      const alertResults = await Promise.all(alertIds.map(async alertId => {
        try {
          return {id: alertId, alert: await api('/api/v1/monitoring/alerts/' + encodeURIComponent(alertId))};
        } catch {
          return {id: alertId, unavailable: true};
        }
      }));
      if (selectedCaseId !== id) return;
      canEdit = c.can_edit !== false;
      const wallets = [];
      if (c.subject_address && c.network) wallets.push([c.network, c.subject_address.trim()]);
      for (const l of Array.isArray(links.items) ? links.items : [])
        if (l.kind === 'wallet' && !wallets.some(w => w[0] === l.network && w[1].toLowerCase() === l.reference.toLowerCase()))
          wallets.push([l.network, l.reference]);
      $('caWallet').innerHTML = wallets.length ? wallets.map(([n, a]) => '<option value="' + e(n) + '|' + e(a) + '">' + e(netName(n)) + ' · ' + e(a) + '</option>').join('')
        : '<option value="">Link a wallet to the case first</option>';
      $('caWallet').disabled = !canEdit || !wallets.length;
      $('caRun').disabled = !canEdit || !wallets.length;
      $('caOut').innerHTML = runsUnavailable ? '<div class="message error">Assistant run history is unavailable.</div>'
        : (Array.isArray(runs.items) && runs.items.length ? runs.items.map(runHtml).join('') : '<div class="empty">The assistant has not been run in this case.</div>');
      if (timeline) {
        const timelineItems = caseTimelineItems(c, links, runs, alertResults);
        timeline.innerHTML = caseTimelineHtml(timelineItems, {linksUnavailable, runsUnavailable,
          alertsUnavailable: alertResults.some(result => result.unavailable)});
      }
    } catch (err) {
      $('caOut').innerHTML = '<div class="message error">' + e(err.message) + '</div>';
      if (timeline) timeline.innerHTML = '<div class="message error">' + e(err.message) + '</div>';
    }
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

  globalThis.caseAssistant = {runHtml, load, save, caseTimelineItems, caseTimelineHtml};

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
