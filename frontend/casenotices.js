// AMLPro S10.14.02: dated copies of an official notice, kept as evidence and compared line by line.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const link = (url, text) => /^https:\/\//.test(String(url || '')) ? `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)}</a>` : e(text);
  const day = t => e(fmtTime(t));
  function listHtml(d) {
    if (!d.notices.length) return `<p>No copy of an official notice in this case.</p><p class="hint">${e(d.note)}</p>`;
    return d.notices.map((n, i) => `<section class="mt" aria-label="${e(n.title)}"><h4>${e(n.title)}</h4><p class="hint" style="overflow-wrap:anywhere">${link(n.url, n.url)}</p><div class="tablewrap">` +
      table(['Read on', 'File', 'Copy', 'Added by'], n.copies.map(c => [day(c.observed_at), `${e(c.filename)}<br><span class="hint mono" style="overflow-wrap:anywhere">SHA-256 ${e(c.sha256)}</span>`, (c.complete ? 'complete' : 'incomplete') + (c.available ? '' : ', file deleted'), e(c.added_by)])) + '</div>' +
      (n.copies.length > 1 ? `<form class="formrow mt" data-notice-form="${i}">${['first', 'second'].map((side, s) => `<label class="hint">${s ? 'with' : 'Compare'} <select class="field" name="${side}">${n.copies.map((c, k) => `<option value="${e(c.id)}"${k === n.copies.length - 2 + s ? ' selected' : ''}>${day(c.observed_at)}</option>`).join('')}</select></label>`).join('')}<button class="btn secondary sm" type="submit">Compare</button></form><div data-notice-out="${i}" aria-live="polite"></div>` : '<p class="hint">Add a second copy of the same page to compare.</p>') + '</section>').join('') + `<p class="hint">${e(d.note)}</p>`;
  }
  const part = p => p ? `<span class="hint">Line ${e(p.line)}${p.lines > 1 ? ` to about ${e(p.line + p.lines - 1)}` : ''}</span><br><span style="white-space:pre-line;overflow-wrap:anywhere">${e(p.text)}${p.cut ? ' …' : ''}</span>` : '—';
  const names = (title, list) => list.length ? `<p><b>${title}</b></p><ul>${list.map(c => `<li style="overflow-wrap:anywhere">${e(c.kind)}: <span class="mono">${e(c.reference)}</span></li>`).join('')}</ul>` : '';
  function compareHtml(d) {
    const LABEL = {added: 'New', removed: 'Gone', changed: 'Changed'};
    return `<p class="mt"><b>${d.status === 'unchanged' ? 'The two texts are the same.' : `${e(d.change_count)} ${d.change_count === 1 ? 'part differs' : 'parts differ'}.`}</b> Older copy ${day(d.first.observed_at)}, newer copy ${day(d.second.observed_at)}.${d.moved_lines ? ` ${e(d.moved_lines)} ${d.moved_lines === 1 ? 'line' : 'lines'} only moved.` : ''}</p>` +
      (d.warning ? `<div class="notice">${e(d.warning)}</div>` : '') + names('Named only in the newer copy', d.named.new) + names('Named only in the older copy', d.named.gone) + (d.named.complete ? '' : '<p class="hint">The texts name more wallets and websites than are compared here.</p>') +
      (d.changes.length ? `<div class="tablewrap">${table(['', 'Older copy', 'Newer copy'], d.changes.map(c => [LABEL[c.kind] || e(c.kind), part(c.before), part(c.after)]))}</div>` : '') + (d.change_count > d.changes.length ? `<p class="hint">Only the first ${e(d.changes.length)} parts are shown.</p>` : '') + `<p class="hint">${e(d.note)}</p>`;
  }
  globalThis.caseNoticesUi = {listHtml, compareHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const form = $('clForm');
    if (!form) return;
    form.parentElement.insertAdjacentHTML('afterend', '<div class="card mt" id="cnoCard"><div class="sectionhead"><div><h3 style="font-size:14px">Official notices</h3><small>Dated text copies of one page, and what changed between them</small></div><button class="btn secondary" type="button" id="cnoLoad">Show notices</button></div><div id="cnoOut" aria-live="polite"></div>' +
      '<form id="cnoForm" class="grid mt hidden" style="gap:8px"><div class="formrow"><label class="hint" style="flex:1 1 220px">Name of the notice<input class="field" id="cnoTitle" required minlength="3" maxlength="200" style="width:100%"></label><label class="hint" style="flex:2 1 280px">https address of the page<input class="field" type="url" id="cnoUrl" required maxlength="1000" style="width:100%"></label></div>' +
      '<label class="hint">Copied text of the page. It is stored as an evidence file.<textarea class="field" id="cnoText" rows="4" required style="width:100%"></textarea></label><div class="formrow"><label class="hint">Read on<input class="field" type="datetime-local" id="cnoWhen" required></label><label class="hint"><input type="checkbox" id="cnoWhole"> This is the whole text of the page</label><button class="btn secondary" type="submit">Store copy</button></div></form></div>');
    let kept = null;                    // a file that was stored although the entry failed is used again
    const base = id => `/api/v1/cases/${encodeURIComponent(id)}/notices`, bad = err => `<div class="message error">${e(err.message)}</div>`;
    const show = d => { $('cnoOut').innerHTML = listHtml(d); $('cnoForm').classList.remove('hidden'); };
    const before = openCase;
    openCase = async function (id) { if (id !== selectedCaseId) { kept = null; $('cnoOut').innerHTML = ''; $('cnoForm').reset(); $('cnoForm').classList.add('hidden'); } return before(id); };
    $('cnoLoad').addEventListener('click', async () => {
      const id = selectedCaseId;
      if (!id) return;
      try { const d = await api(base(id)); if (selectedCaseId === id) show(d); } catch (err) { if (selectedCaseId === id) $('cnoOut').innerHTML = bad(err); }
    });
    $('cnoOut').addEventListener('submit', async ev => {
      const f = ev.target.closest('[data-notice-form]'), id = selectedCaseId;
      if (!f) return;
      ev.preventDefault();
      const out = $('cnoOut').querySelector(`[data-notice-out="${f.dataset.noticeForm}"]`);
      try { out.innerHTML = compareHtml(await api(`${base(id)}/compare?first=${encodeURIComponent(f.elements.first.value)}&second=${encodeURIComponent(f.elements.second.value)}`)); } catch (err) { out.innerHTML = bad(err); }
    });
    $('cnoForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const id = selectedCaseId, button = $('cnoForm').querySelector('[type=submit]'), text = $('cnoText').value;
      button.disabled = true;
      try {
        if (!kept || kept.text !== text || kept.id !== id) {
          const fd = new FormData();
          fd.append('file', new File([text], `notice-${$('cnoWhen').value.slice(0, 10)}.txt`, {type: 'text/plain'}));
          fd.append('label', `Copy of an official notice: ${$('cnoTitle').value}`.slice(0, 180));
          kept = {id, text, file: (await api(`/api/v1/cases/${encodeURIComponent(id)}/evidence/files`, {method: 'POST', body: fd})).id};
        }
        const d = await api(base(id), {method: 'POST', body: JSON.stringify({file_id: kept.file, url: $('cnoUrl').value.trim(), title: $('cnoTitle').value, observed_at: new Date($('cnoWhen').value).toISOString(), complete: $('cnoWhole').checked})});
        kept = null;
        if (selectedCaseId === id) { show(d); $('cnoText').value = ''; $('cnoWhole').checked = false; }
        notify('The copy is stored as evidence.', 'success');
      } catch (err) { notify(err.message, 'error'); } finally { button.disabled = false; }
    });
  });
})();
