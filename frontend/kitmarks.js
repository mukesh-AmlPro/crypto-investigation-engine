// AMLPro S10.11.03, S10.15.06: parts that recorded websites share, and known faults in the libraries they load. Reads saved evidence only.
'use strict';
(function () {
  const e = s => escapeHtml(s), hint = xs => xs.map(x => `<p class="hint">${e(x)}</p>`).join(''), grid = (heads, rows) => `<div class="tablewrap">${table(heads, rows)}</div>`;
  const HOW = '<p class="hint">A recording is what a browser saves in its developer tools under Network, "Save all as HAR". Rename the file to end in .json and add it to this case as evidence. It can contain your own sign-in data for that site, so record a page only while signed out. The upload check refuses a file that shows page code in its first 4,000 characters; such a short recording cannot be added. Then keep the recording outside AMLPro and write the parts that you see in it as a note in this case by hand.</p>';
  const missing = d => d.not_read.length ? `<div class="notice"><b>Not read, so unknown:</b> ${d.not_read.map(x => `${e(x.filename)} (${e(x.reason)})`).join('; ')}</div>` : '';

  function kitMarksHtml(d) {
    const short = m => m.kind === 'script' || m.kind === 'page skeleton' ? `<span title="${e(m.value)}">SHA-256 ${e(m.value.slice(0, 16))}…</span>` : e(m.value);
    if (!d.sites.length) return missing(d) + `<p>This case has no browser recording that could be read.</p>${HOW}`;
    return missing(d) + `<p>${e(d.sites.length)} recorded site(s) in this case, compared with ${e(d.sites_compared)} site(s) in the cases that you can open.</p>` +
      (d.marks.length ? '<h4 class="mt">Which sites share how many parts</h4>' + grid(['Sites', 'Shared parts'], d.pairs.map(p => [p.sites.map(e).join('<br>'), e(p.marks)])) +
        '<h4 class="mt">Shared parts</h4>' + grid(['What', 'Mark', 'Sites'], d.marks.map(m => [e(d.kinds[m.kind] || m.kind), `<span class="mono" style="overflow-wrap:anywhere">${short(m)}</span>${m.names.length ? `<br><small class="hint">${e(m.names.join(', '))}</small>` : ''}` +
          (m.recorded_in_cases.length ? `<br><small class="hint">Also a recorded wallet in: ${e(m.recorded_in_cases.map(c => c.title).join(', '))}</small>` : ''), m.sites.map(s => `${e(s.site)} <small class="hint">(${e(s.case)}, ${e(s.filename)})</small>`).join('<br>')])) +
        (d.mark_count > d.marks.length ? `<p class="hint">${e(d.mark_count - d.marks.length)} more are not shown.</p>` : '') : '<p>No shared part was found in what was read.</p>') +
      '<h4 class="mt">What was read in this case</h4>' + grid(['Site', 'Recorded', 'Scripts', 'Common parts left out', 'Without content'], d.sites.map(s => [e(s.site), s.recorded_at ? e(fmtTime(s.recorded_at)) : 'unknown', e(s.scripts), e(s.left_out), e(s.without_content)])) +
      (d.services_left_out.length ? `<details class="mt"><summary style="min-height:24px">Known tokens and services left out (${e(d.services_left_out.length)})</summary>${grid(['Address', 'Why'], d.services_left_out.map(s => [`<span class="mono">${e(s.value)}</span>`, e(s.why)]))}</details>` : '') +
      (d.platforms_left_out ? `<p class="hint">${e(d.platforms_left_out)} page(s) on sites with pages of many people were left out.</p>` : '') + hint(d.notes);
  }

  function librariesHtml(d) {
    const faults = l => l.faults == null ? `<span class="badge b-warn">${e(l.state)}</span>` : l.faults.length ? '<ul>' + l.faults.map(f => `<li style="overflow-wrap:anywhere">${e(f.id)}${f.cve.length ? ` (${e(f.cve.join(', '))})` : ''}: ${e(f.summary || 'no summary')}. Severity: ${e(f.severity)}. ` +
      `${f.fixed_in.length ? 'Repaired in ' + e(f.fixed_in.join(', ')) : 'No repaired version stated'}.</li>`).join('') + '</ul>' + (l.faults_total > l.faults.length || l.more ? '<p class="hint">Not all are listed.</p>' : '') : 'No fault listed for this version';
    if (!d.sites_read) return missing(d) + `<p>This case has no browser recording that could be read.</p>${HOW}`;
    if (!d.libraries.length) return missing(d) + `<p>No known public library was recognised in ${e(d.sites_read)} recorded site(s).</p>${hint(d.notes)}`;
    return missing(d) + grid(['Library', 'Version', 'Sites', ...(d.looked_up ? ['Known faults'] : [])], d.libraries.map(l => [e(l.library), l.version ? e(l.version) : 'not stated', l.sites.map(e).join('<br>'), ...(d.looked_up ? [faults(l)] : [])])) +
      (d.looked_up ? `<p class="hint">Source: ${e(d.source)} · ${e(fmtTime(d.retrieved_at))}</p>` : '<button class="btn secondary" type="button" data-kit="libraries-check">Look up known faults</button><p class="hint">Sends only the names and versions of these libraries to osv.dev.</p>') + hint(d.notes);
  }

  document.addEventListener('DOMContentLoaded', () => {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="kitCard"><div class="sectionhead"><div><h3 style="font-size:14px">Recorded websites</h3><small>Parts that websites in your browser recordings share, and the public libraries they load</small></div></div>' +
      '<div class="formrow"><button class="btn secondary" type="button" data-kit="marks">Find shared parts</button><button class="btn secondary" type="button" data-kit="libraries">List libraries</button></div><div id="kitOut" aria-live="polite"></div></div>');
    const before = openCase;
    openCase = async function (id) { $('kitOut').innerHTML = ''; return before(id); };
    $('kitCard').addEventListener('click', async event => {
      const button = event.target.closest('[data-kit]'), id = selectedCaseId;
      if (!button || !id) return;
      const what = button.dataset.kit;
      let html;
      button.disabled = true; $('kitOut').innerHTML = '<div class="message">Reading the recordings…</div>';
      try { html = what === 'marks' ? kitMarksHtml(await api(`/api/v1/cases/${encodeURIComponent(id)}/kit-marks`)) : librariesHtml(await api(`/api/v1/cases/${encodeURIComponent(id)}/page-libraries${what === 'libraries-check' ? '?look_up=true' : ''}`)); }
      catch (err) { html = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
      if (selectedCaseId === id) $('kitOut').innerHTML = html;
    });
  });
  globalThis.kitMarksUi = {kitMarksHtml, librariesHtml};
})();
