// AMLPro S10.6 and S10.6.03: company records of a case. Legal matters stay apart by stage; policy points are what the company says about itself.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const link = (url, text) => /^https:\/\//.test(String(url || '')) ? `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)}</a>` : e(text);
  const entry = (r, d, edit) => `<li>${r.kind === 'policy' ? `<b>${e(d.says[r.says])}.</b> ` : ''}${e(r.summary)}<br><span class="hint">${link(r.source_url, r.source)}${r.published_on ? `, dated ${e(r.published_on)}` : ', page without a date'}, read ${e(r.observed_on)} by ${e(r.author)}</span>` +
    (r.correction_reason ? `<br><span class="hint">Corrects an earlier entry: ${e(r.correction_reason)}</span>` : '') + (edit ? ` <button class="link" type="button" data-company-correct="${e(r.id)}">Correct</button>` : '') + '</li>';
  function companyHtml(c, d, edit) {
    const legal = Object.entries(d.stages).filter(([k]) => c.legal[k].length), any = legal.length;
    return `<section class="mt" aria-label="${e(c.company)}"><h4>${e(c.company)}</h4><h5>Legal matters</h5>` + (any ? legal.map(([k, text]) => `<p style="margin:8px 0 0"><b>${e(text)}</b></p><ul>${c.legal[k].map(r => entry(r, d, edit)).join('')}</ul>`).join('') : '<p class="hint">Nothing recorded. That does not mean that there is nothing.</p>') +
      `<h5>What the company says about its own rules</h5><div class="tablewrap">${table(['Topic', 'Recorded'], Object.entries(d.topics).map(([k, text]) => [e(text), c.policy[k].length ? `<ul style="margin:0">${c.policy[k].map(r => entry(r, d, edit)).join('')}</ul>` : '<span class="hint">nothing recorded</span>']))}</div>` +
      (c.corrected.length ? `<details><summary>Corrected entries (${c.corrected.length})</summary><ul>${c.corrected.map(r => entry(r, d, false)).join('')}</ul></details>` : '') + '</section>';
  }
  const listHtml = (d, edit) => (d.companies.length ? d.companies.map(c => companyHtml(c, d, edit)).join('') : '<p>No company is recorded in this case.</p>') + `<p class="hint">${e(d.note)}</p>`;
  const options = (o, first) => `<option value="">${e(first)}</option>` + Object.entries(o).map(([k, v]) => `<option value="${e(k)}">${e(v.split(':')[0])}</option>`).join('');
  const field = (id, label, more) => `<label class="hint" style="flex:1 1 220px">${e(label)}<input class="field" id="${id}" style="width:100%" ${more}></label>`;
  const formHtml = d => `<form id="ccrForm" class="grid mt" style="gap:8px"><p class="message hidden" id="ccrFixing"></p><div class="formrow">${field('ccrCompany', 'Company', 'required minlength="2" maxlength="180"')}<label class="hint">Kind<select class="field" id="ccrKind"><option value="legal">Legal matter</option><option value="policy">Policy statement of the company</option></select></label></div>` +
    `<div class="formrow" id="ccrLegal"><label class="hint">Stage that the source reports<select class="field" id="ccrStage">${options(d.stages, 'Choose the stage')}</select></label></div>` +
    `<div class="formrow hidden" id="ccrPolicy"><label class="hint">Topic<select class="field" id="ccrTopic">${options(d.topics, 'Choose a topic')}</select></label><label class="hint">The company<select class="field" id="ccrSays">${options(d.says, 'Choose')}</select></label></div>` +
    `<div class="formrow">${field('ccrSource', 'Source, for example the name of the court or page', 'required minlength="2" maxlength="160"')}${field('ccrUrl', 'Public https link, without ? or #', 'type="url" required maxlength="1000"')}</div>` +
    `<div class="formrow">${field('ccrDated', 'Date of the source', 'type="date"')}${field('ccrRead', 'Date when you read it', 'type="date" required')}</div><label class="hint">What it says, in your words. No names of people.<textarea class="field" id="ccrText" rows="2" required minlength="3" maxlength="1000" style="width:100%"></textarea></label>` +
    `<label class="hint hidden" id="ccrWhyBox">Reason for the correction<input class="field" id="ccrWhy" minlength="5" maxlength="500" style="width:100%"></label><div class="formrow"><button class="btn secondary" type="submit">Save entry</button><button class="btn secondary hidden" type="button" id="ccrCancel">Cancel correction</button></div></form>`;
  function body(value, fixing) {
    const legal = value('ccrKind') === 'legal';
    return {company: value('ccrCompany').trim(), kind: value('ccrKind'), ...(legal ? {stage: value('ccrStage') || null} : {topic: value('ccrTopic') || null, says: value('ccrSays') || null}), source: value('ccrSource').trim(), source_url: value('ccrUrl').trim(),
      published_on: value('ccrDated') || null, observed_on: value('ccrRead'), summary: value('ccrText').trim(), ...(fixing ? {correction_of: fixing, correction_reason: value('ccrWhy').trim()} : {})};
  }
  globalThis.companyRecordsUi = {listHtml, formHtml, body};

  document.addEventListener('DOMContentLoaded', () => {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="ccrCard"><div class="sectionhead"><div><h3 style="font-size:14px">Company records</h3><small>Legal matters by stage, and what a company says about its own compliance rules</small></div>' +
      '<button class="btn secondary" type="button" id="ccrLoad">Show company records</button></div><div id="ccrOut" aria-live="polite"></div><div id="ccrFormBox"></div></div>');
    let data = null, fixing = null;
    const clear = () => { data = null; fixing = null; $('ccrOut').innerHTML = $('ccrFormBox').innerHTML = ''; };
    const show = d => { data = d; fixing = null; $('ccrOut').innerHTML = listHtml(d, true); $('ccrFormBox').innerHTML = formHtml(d); kind(); };
    const kind = () => { const legal = $('ccrKind').value === 'legal'; $('ccrLegal').classList.toggle('hidden', !legal); $('ccrPolicy').classList.toggle('hidden', legal); $('ccrStage').required = legal; $('ccrTopic').required = $('ccrSays').required = !legal; $('ccrDated').required = legal; };
    const url = id => `/api/v1/cases/${encodeURIComponent(id)}/company-records`;
    const before = openCase;
    openCase = async function (id) { clear(); return before(id); };
    $('ccrCard').addEventListener('change', ev => { if (ev.target.id === 'ccrKind') kind(); });
    $('ccrCard').addEventListener('click', async ev => {
      const fix = ev.target.closest('[data-company-correct]');
      if (ev.target.id === 'ccrCancel') { show(data); return; }
      if (fix && data) {
        const r = data.companies.flatMap(c => [...Object.values(c.legal), ...Object.values(c.policy)].flat()).find(x => x.id === fix.dataset.companyCorrect);
        show(data); fixing = r.id;
        for (const [id, v] of Object.entries({ccrCompany: r.company, ccrKind: r.kind, ccrStage: r.stage, ccrTopic: r.topic, ccrSays: r.says, ccrSource: r.source, ccrUrl: r.source_url, ccrDated: r.published_on, ccrRead: r.observed_on, ccrText: r.summary})) $(id).value = v || '';
        kind(); $('ccrCompany').readOnly = true; $('ccrKind').disabled = true; $('ccrWhyBox').classList.remove('hidden'); $('ccrWhy').required = true; $('ccrCancel').classList.remove('hidden');
        $('ccrFixing').textContent = 'You are correcting an entry. The earlier one stays in the history.'; $('ccrFixing').classList.remove('hidden'); $('ccrText').focus();
      }
      if (ev.target.id !== 'ccrLoad' || !selectedCaseId) return;
      const id = selectedCaseId;
      try { const d = await api(url(id)); if (selectedCaseId === id) show(d); }
      catch (err) { if (selectedCaseId === id) { clear(); $('ccrOut').innerHTML = `<div class="message error">The company records could not be loaded, so it is unknown what is recorded. ${e(err.message)}</div>`; } }
    });
    $('ccrCard').addEventListener('submit', async ev => {
      if (ev.target.id !== 'ccrForm') return;
      ev.preventDefault();
      const id = selectedCaseId, button = ev.target.querySelector('[type=submit]');
      button.disabled = true;
      try { const d = await api(url(id), {method: 'POST', body: JSON.stringify(body(x => $(x).value, fixing))}); if (selectedCaseId === id) show(d); notify('Company record saved.', 'success'); }
      catch (err) { notify(err.message, 'error'); button.disabled = false; }
    });
  });
})();
