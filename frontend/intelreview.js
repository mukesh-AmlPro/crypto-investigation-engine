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
      $('lbHistory').scrollIntoView({behavior: globalThis.amlproScrollBehavior?.() || 'auto'});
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

  // S10.12.01: submitter history next to each submission (guard against intelligence poisoning).
  function reliabilityHtml(rel) {
    if (!rel) return '';
    return `<br><span class="hint">${e(rel.approved)} approved · ${e(rel.rejected)} rejected · ${e(rel.last_24h)} in 24 h</span>` +
      (rel.warnings || []).map(w => `<br><b>${e(w)}</b>`).join('');
  }

  async function loadQueue() {
    if (!(signedInUser && signedInUser.role === 'super_admin')) return;
    try {
      const d = await api('/api/v1/labels/review-queue');
      const opts = (typeof CLASSIFICATIONS !== 'undefined' ? CLASSIFICATIONS : []).map(c => `<option>${e(c)}</option>`).join('');
      $('lbQueue').innerHTML = table(['Submitted', 'By', 'Network / address', 'Record', 'Source', 'Decision'], d.items.map(r => [e(fmtTime(r.retrieved_at)), e(r.created_by) + reliabilityHtml(r.submitter_reliability),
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


  function divergenceEscape(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  }
  function divergenceSafeUrl(value) {
    try { const url = new URL(String(value)); if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return ''; return url.href; }
    catch (_) { return ''; }
  }
  function divergenceRequestPath(network, address) {
    return '/api/v1/labels/source-divergence/' + encodeURIComponent(String(network).trim()) + '/' + encodeURIComponent(String(address).trim());
  }
  function sourceDivergenceErrorMessage(error) {
    const code = error && Number(error.status);
    if (code === 401 || code === 403) return 'You are not authorized to view this source comparison.';
    if (code === 422) return 'The address is invalid for the selected network.';
    if (code === 404) return 'This network is unsupported or this server does not provide the comparison endpoint.';
    return 'Stored source comparison could not be loaded. Try again later.';
  }

  function renderSourceDivergence(data) {
    if (!data || typeof data !== 'object' || !Array.isArray(data.source_reports) ||
        !Number.isInteger(data.source_count) || !Number.isInteger(data.unverified_source_metadata_count) ||
        data.unverified_source_metadata_count < 0 || data.source_count !== data.source_reports.length) {
      return '<p class="message error" role="status">The source comparison response is unavailable or malformed.</p>';
    }
    const state = String(data.state || '');
    const divergence = data.category_divergence === true || state === 'CATEGORY_DIVERGENCE_REVIEW';
    const messages = {
      CATEGORY_DIVERGENCE_REVIEW: 'Different category sets were returned for cited sources. Requires analyst review.',
      CORROBORATING_CATEGORIES: 'Cited sources return matching category sets. This does not independently verify source truth.',
      SINGLE_SOURCE: 'Only one usable cited source was returned; independent comparison is unavailable.',
      SOURCE_METADATA_INSUFFICIENT: 'Stored labels lack sufficient safe source metadata for comparison.',
      NO_LABELS: 'No approved stored labels from usable sources were returned.'
    };
    const heading = Object.hasOwn(messages, state) ? messages[state] : 'The server returned an unrecognized comparison state.';
    let html = '<section class="card mt" aria-label="Stored label source comparison"><h3>Stored label source comparison</h3>' +
      '<p role="status" class="message ' + (divergence ? 'warning' : '') + '">' + divergenceEscape(heading) + '</p>' +
      '<p class="hint">Sources and categories below are reported as stored. Divergent categories may describe coexisting roles; they do not prove a source is wrong, establish address ownership, or imply criminal conduct. This read-only view does not change labels, screening results, or risk scores.</p>' +
      '<p class="hint">Network: <span class="mono">' + divergenceEscape(data.network || 'unavailable') + '</span> · Address: <span class="mono">' + divergenceEscape(data.address || 'unavailable') + '</span> · Sources returned: ' + data.source_count + ' · Records with unusable source metadata: ' + data.unverified_source_metadata_count + '</p>';
    if (typeof data.interpretation === 'string' && data.interpretation.trim()) {
      html += '<p class="hint">Server interpretation: ' + divergenceEscape(data.interpretation) + '</p>';
    }
    if (data.source_reports.length) {
      html += '<div class="grid" style="gap:8px">';
      for (const report of data.source_reports) {
        if (!report || typeof report !== 'object' || !Array.isArray(report.categories)) continue;
        const sourceNames = Array.isArray(report.sources) ? report.sources.map(divergenceEscape).join(', ') : '';
        const url = divergenceSafeUrl(report.source_url);
        const categories = report.categories.map(value => '<li>Source-reported category: <span class="tag">' + divergenceEscape(value) + '</span></li>').join('');
        const list = (key, label) => Array.isArray(report[key]) && report[key].length
          ? '<p class="hint">' + label + ': ' + report[key].map(divergenceEscape).join(', ') + '</p>' : '';
        html += '<article class="card"><h4>' + (sourceNames || 'Publisher unavailable') + '</h4>' +
          (url ? '<p><a class="link" href="' + divergenceEscape(url) + '" target="_blank" rel="noopener noreferrer">Open cited source</a></p>' :
            '<p class="hint">A safe HTTP(S) source link was not returned.</p>') +
          '<ul>' + categories + '</ul>' +
          list('classifications', 'Source-reported classification') +
          list('confidence', 'Stored confidence') +
          list('publication_dates', 'Publication date') +
          list('last_reviewed', 'Last reviewed') +
          '</article>';
      }
      html += '</div>';
    }
    html += '</section>';
    return html;
  }
  function mountSourceDivergence() {
    const page = document.querySelector('[data-page="labels"]');
    if (!page || page.querySelector('[data-source-divergence]')) return;
    const panel = document.createElement('section');
    panel.className = 'card mt';
    panel.setAttribute('data-source-divergence', 'true');
    panel.setAttribute('aria-labelledby', 'sourceDivergenceHeading');
    panel.innerHTML = '<div class="sectionhead"><div><h2 id="sourceDivergenceHeading">Compare stored label sources</h2>' +
      '<small>Authenticated, tenant-scoped comparison of approved stored labels; no provider calls.</small></div></div>' +
      '<form class="formrow" data-source-divergence-form>' +
      '<label for="sourceDivergenceNetwork">Network</label><input style="flex:1 1 140px" class="field" id="sourceDivergenceNetwork" name="network" minlength="2" maxlength="40" pattern="[a-z0-9-]+" required>' +
      '<label for="sourceDivergenceAddress">Address</label><input style="flex:3 1 260px" class="field" id="sourceDivergenceAddress" name="address" minlength="2" maxlength="130" required>' +
      '<button class="btn secondary" type="submit">Compare stored sources</button></form>' +
      '<p class="hint" data-source-divergence-status role="status" aria-live="polite">Enter a network and address to compare stored source records.</p>' +
      '<div data-source-divergence-result aria-live="polite"></div>';
    page.insertBefore(panel, document.getElementById('lbQueueCard') || null);   // below the list: people come to search a label first
    const form = panel.querySelector('[data-source-divergence-form]');
    const status = panel.querySelector('[data-source-divergence-status]');
    const result = panel.querySelector('[data-source-divergence-result]');
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const button = form.querySelector('button[type="submit"]');
      const network = form.elements.namedItem('network').value.trim();
      const address = form.elements.namedItem('address').value.trim();
      button.disabled = true;
      status.textContent = 'Loading stored label source comparison…';
      result.replaceChildren();
      try {
        const data = await api(divergenceRequestPath(network, address));
        result.innerHTML = renderSourceDivergence(data);
        status.textContent = data && data.state === 'CATEGORY_DIVERGENCE_REVIEW'
          ? 'Comparison returned; analyst review is required for differing category sets.'
          : 'Comparison returned. Review the source records and limitations below.';
      } catch (error) {
        status.textContent = sourceDivergenceErrorMessage(error);
      } finally { button.disabled = false; }
    });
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
        e(r.contact || '—') + (r.credit_name ? `<br><span class="hint">Wants credit as: ${e(r.credit_name)}</span>` : ''),
        r.status === 'unverified' ? `<div class="grid" style="gap:6px"><label class="hint" ${r.scam_type === 'attribution reference' ? 'hidden' : ''}><input type="checkbox" data-srrec="${e(r.id)}"> Create intelligence record as</label>` +
          `<select class="field" data-srclass="${e(r.id)}" ${r.scam_type === 'attribution reference' ? 'hidden' : ''}>${opts}</select><input class="field" data-srnote="${e(r.id)}" placeholder="${r.scam_type === 'attribution reference' ? 'How did you verify the source?' : 'Review note'}">` +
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
    mountSourceDivergence();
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
