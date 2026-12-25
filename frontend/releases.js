// AMLPro S1.12.05: requests to let case content leave the platform, and the decision of the reviewer or the Super Admin.
'use strict';
(function () {
  const e = s => escapeHtml(s), URL_ = '/api/v1/releases', when = t => e(fmtTime(t));
  const STATUS = {waiting: 'waiting', released: 'released', refused: 'refused'};
  let state = {required: false, items: []};
  globalThis.releaseListHtml = function (d) {
    const intro = `<p>${d.required ? '<b>Your organisation requires a release</b> before case content leaves AMLPro.' : 'No release is required now. The Super Admin can require it in the workspace review policy on the Screening page.'}</p>`;
    if (!d.items.length) return `${intro}<p>No release request that you can see.</p><p class="hint">${e(d.note)}</p>`;
    return intro + `<div class="tablewrap">${table(['Content', 'Asked by', 'Status', ''], d.items.map(r => [`${e(r.what)}: ${e(r.title)}<br><span class="hint">${e(r.id)}${r.case_id ? ' · case ' + e(r.case_id) : ''} · SHA-256 <span class="mono">${e(r.content_sha256)}</span></span>`,
      `${e(r.requested_by)}<br><span class="hint">${when(r.requested_at)}</span>`, `<b>${e(STATUS[r.status] || r.status)}</b>` + r.history.slice(-1).map(h => `<br><span class="hint">${e(h.decided_by)}, ${when(h.decided_at)}${h.note ? ' · ' + e(h.note) : ''}</span>`).join(''),
      `<button class="btn secondary sm" type="button" data-rel-open="${e(r.id)}">${r.can_decide ? 'Read and decide' : 'Read'}</button>`]))}</div>` + (d.partial ? '<p class="hint"><b>Only the newest requests are listed.</b></p>' : '') + `<p class="hint">${e(d.note)}</p>`;
  };
  globalThis.releaseReadHtml = function (r, preview) {
    const c = r.content;
    return `<h4 class="mt">${e(r.what)}: ${e(r.title)}</h4><p class="hint">This is exactly the content that would leave, SHA-256 <span class="mono">${e(r.content_sha256)}</span></p>` + (r.own_request ? '<p class="hint"><b>This is your own request.</b></p>' : '') +
      (preview || '') + `<details${preview ? '' : ' open'}><summary>Full content</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:420px;overflow:auto" tabindex="0">${e(typeof c === 'string' ? c : JSON.stringify(c, null, 2))}</pre></details>` +
      (r.can_decide ? `<div class="formrow mt"><input class="field" id="relNote" maxlength="1000" aria-label="Note" placeholder="Note (needed to refuse)">` + (r.status === 'released' ? '' : '<button class="btn" type="button" data-rel-do="released">Release this content</button>') +
        (r.status === 'refused' ? '' : `<button class="btn secondary" type="button" data-rel-do="refused">${r.status === 'released' ? 'Stop the release' : 'Refuse'}</button>`) + '</div>' : '');
  };
  globalThis.releasesUi = {required: () => state.required === true};

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="cases"]');
    if (!page) return;
    page.insertAdjacentHTML('beforeend', '<div class="card mt" id="relCard"><div class="sectionhead"><div><h2>Releases</h2><small>Case content that leaves AMLPro</small></div><button class="btn secondary" type="button" id="relRefresh">Refresh</button></div><div id="relList" aria-live="polite"></div><div id="relRead"></div></div>');
    let open = null;
    const load = async () => {
      try { state = await api(URL_); $('relList').innerHTML = globalThis.releaseListHtml(state); }
      catch (err) { $('relList').innerHTML = `<div class="message error">The release requests could not be loaded. ${e(err.message)}</div>`; }
    };
    const read = async id => {
      try {
        open = await api(`${URL_}/${encodeURIComponent(id)}`);
        $('relRead').innerHTML = globalThis.releaseReadHtml(open, open.kind === 'case_report' ? globalThis.caseReportUi.renderReportPreview(open.content) : '');
      } catch (err) { $('relRead').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    };
    $('relRefresh').addEventListener('click', load);
    $('relCard').addEventListener('click', async ev => {
      const row = ev.target.closest('[data-rel-open]'), act = ev.target.closest('[data-rel-do]');
      if (row) { read(row.dataset.relOpen); return; }
      if (!act || !open) return;
      act.disabled = true;
      try { await api(`${URL_}/${encodeURIComponent(open.id)}/decision`, {method: 'POST', body: JSON.stringify({outcome: act.dataset.relDo, content_sha256: open.content_sha256, note: $('relNote').value})}); notify('Decision saved.', 'success'); await load(); await read(open.id); }
      catch (err) { act.disabled = false; notify(err.message, 'error'); }
    });
    // A plain download link would save the refusal as a broken file, so the message is shown instead.
    document.addEventListener('click', ev => {
      const a = ev.target.closest && ev.target.closest('a[download][href*="/evidence-graph"], a[download][href*="/workspace/investigations/"]');
      if (!a || !globalThis.releasesUi.required()) return;
      ev.preventDefault();
      downloadGet(a.getAttribute('href'), 'amlpro-graph.graphml').catch(err => { notify(err.message, 'error'); load(); });
    });
    const onPage = () => { if (signedInUser && ['cases', 'investigations'].includes((location.hash || '').slice(1))) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); load(); } }, 500);
  });
})();
