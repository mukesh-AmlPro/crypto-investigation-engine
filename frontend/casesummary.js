// AMLPro S8.9: the summary that opens the case report, written by the investigator.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  globalThis.caseSummaryHtml = function (d) {
    const c = d.current;
    return `<p class="hint">${c ? `In the report now: version ${e(c.version)}, written by ${e(c.written_by)} at ${e(String(c.written_at).slice(0, 16).replace('T', ' '))} UTC.` : 'The report has no summary now.'}</p>` +
      `<label class="hint" for="rsText">Summary</label><textarea class="field" id="rsText" rows="14" maxlength="${e(d.max_length)}" style="width:100%">${e(c ? c.text : d.starting_text)}</textarea>` +
      `${c ? '' : `<p class="hint">This starting text comes from the records of the case. Replace every ${e(d.gap)}.</p>`}<div class="formrow"><button class="btn" type="button" id="rsSave">Save summary</button><span id="rsSaid" role="status"></span></div><p class="hint">${e(d.note)}</p>` +
      (d.versions.length > 1 ? `<details><summary>Earlier versions (${e(d.versions.length - 1)})</summary>${d.versions.slice(1).map(v => `<h4>Version ${e(v.version)}, ${e(v.written_by)}</h4><p style="white-space:pre-wrap;overflow-wrap:anywhere">${e(v.text || 'Taken out of the report')}</p>`).join('')}</details>` : '');
  };
  document.addEventListener('DOMContentLoaded', () => {
    const at = $('caseCustodyCard') || $('ccaCard');
    if (!at) return;
    at.insertAdjacentHTML('beforebegin', '<div class="card mt" id="reportSummaryCard"><div class="sectionhead"><div><h3 style="font-size:14px">Summary for the report</h3><small>Your own words, shown at the start of the case report</small></div>' +
      '<button class="btn secondary" type="button" id="rsBtn">Write or read</button></div><div id="rsOut"></div></div>');
    const before = openCase, url = id => `/api/v1/cases/${encodeURIComponent(id)}/report-summary`;
    openCase = async function (id) { $('rsOut').innerHTML = ''; return before(id); };
    const load = async id => { const d = await api(url(id)); if (selectedCaseId === id) $('rsOut').innerHTML = globalThis.caseSummaryHtml(d); };
    $('reportSummaryCard').addEventListener('click', async ev => {
      const button = ev.target.closest('#rsBtn,#rsSave'), id = selectedCaseId;
      if (!button || !id) return;
      button.disabled = true;
      try {
        if (button.id === 'rsSave') { await api(url(id), {method: 'POST', body: JSON.stringify({text: $('rsText').value})}); await load(id); if ($('rsSaid')) $('rsSaid').textContent = 'Saved.'; }
        else await load(id);
      } catch (err) { if (button.id === 'rsSave' && $('rsSaid')) $('rsSaid').textContent = err.message; else $('rsOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
    });
  });
})();
