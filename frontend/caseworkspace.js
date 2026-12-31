// AMLPro S12.21.06: the open case as a page of its own. A strip says whose it is, what it is about and what is due; the parts stand in tabs (pagetabs.js).
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const cell = (label, value) => `<div><small>${label}</small><b>${value}</b></div>`;
  // c: the case as the server gave it. tasks: null when they could not be loaded, which is not the same as none.
  function stripHtml(c, tasks, networkOf) {
    const net = networkOf(c.network), open = (tasks || []).filter(t => t.status === 'open'), next = open.filter(t => t.due_date).sort((a, b) => String(a.due_date).localeCompare(String(b.due_date)))[0];
    const files = (c.evidence_files || []).filter(f => !f.deleted_at).length, refs = (c.evidence || []).length;
    return cell('Priority', `<span class="${badgeClass(String(c.priority || '').replace(/^./, x => x.toUpperCase()))}">${e(c.priority || 'not set')}</span>`) + cell('Assigned to', e(c.assigned_to || 'nobody')) +
      cell('Subject', c.subject_address ? (net ? addrLink(net, c.subject_address) : `<span class="mono">${e(short(c.subject_address))}</span>`) : 'not set') + cell('Evidence', `${e(files)} ${files === 1 ? 'file' : 'files'}, ${e(refs)} ${refs === 1 ? 'reference' : 'references'}`) +
      cell('Open tasks', tasks ? e(open.length) : 'not loaded') + cell('Next date', !tasks ? 'not loaded' : next ? `${e(next.due_date)}${next.overdue ? ' <span class="badge b-bad">overdue</span>' : ''}<br><small>${e(next.title)}</small>` : 'none set') + cell('Updated', e(fmtTime(c.updated_at)));
  }
  const actionsHtml = c => (c.can_edit === false ? '' : '<button class="btn secondary sm" type="button" data-case-go="caseNote">Add note</button><button class="btn secondary sm" type="button" data-case-go="evidenceFile">Add evidence</button>') +
    (c.subject_address ? '<button class="btn secondary sm" type="button" data-case-canvas>Investigation graph</button>' : '') + '<button class="btn secondary sm" type="button" data-case-pdf>PDF report</button><button class="btn sm" type="button" data-case-go="crPreviewBtn">Create report</button>';
  globalThis.caseWorkspaceUi = {stripHtml, actionsHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const detail = $('caseDetail'), tabs = globalThis.pageTabs;
    if (!detail || !tabs) return;
    // the report buttons get a card of their own; what stood below the case card belongs to the case
    const buttons = $('crPdf').parentElement, card = document.createElement('div');
    card.className = 'card mt'; card.id = 'caseReportCard';
    card.innerHTML = '<div class="sectionhead"><div><h3 style="font-size:14px">Case report</h3><small>Look at it first, then download it</small></div></div>';
    card.append(buttons); if ($('crPreviewPanel')) card.append($('crPreviewPanel'));
    detail.append(card);
    for (const id of ['reportSummaryCard', 'caseCustodyCard']) if ($(id)) detail.append($(id));
    detail.querySelector('.sectionhead').insertAdjacentHTML('afterend', '<div class="ds-strip" id="caseStrip" aria-live="polite"></div><div class="formrow" id="caseActions" role="group" aria-label="Case actions" style="margin-bottom:12px"></div>');
    const networkOf = name => typeof NETS !== 'undefined' ? NETS.find(n => [n.id, n.name, n.symbol].some(x => String(x || '').toLowerCase() === String(name || '').toLowerCase()))?.id : undefined;
    let shown = null;
    const before = openCase;
    openCase = async function (id) {
      const out = await before(id), c = globalThis.openCaseRecord;
      if (detail.classList.contains('hidden') || !c || c.id !== selectedCaseId) { if (detail.classList.contains('hidden')) { tabs.label('casesView', 'one', ''); tabs.show('casesView', 'list'); } return out; }
      if (c.id !== id) return out;
      tabs.label('casesView', 'one', c.title.length > 44 ? c.title.slice(0, 42) + '…' : c.title);
      tabs.show('casesView', 'one');
      const fresh = shown !== id;
      shown = id;
      if (fresh) { tabs.show('case', 'notes'); if ((location.hash || '').slice(1) === 'cases') window.scrollTo({top: 0}); }
      // The button that opened the case went away with the list; without this the next Tab starts at the top of the page.
      const at = document.activeElement;
      if (fresh && detail.closest('.page.active') && (!at || at === document.body || at.closest('.pt-off'))) { const h = $('selectedCaseTitle'); h.tabIndex = -1; h.focus({preventScroll: true}); }
      // The row is drawn again after every save or download; whoever works with the keyboard keeps the same action.
      const acts = $('caseActions'), held = acts.contains(document.activeElement) ? [...document.activeElement.attributes].filter(a => a.name.startsWith('data-case-')).map(a => `[${a.name}="${CSS.escape(a.value)}"]`).join('') : '';
      $('caseStrip').innerHTML = stripHtml(c, [], networkOf); acts.innerHTML = actionsHtml(c);
      if (held) acts.querySelector(held)?.focus({preventScroll: true});
      document.dispatchEvent(new CustomEvent('amlpro:case-open'));
      tabs.count('case', 'notes', (c.evidence_files || []).filter(f => !f.deleted_at).length + (c.notes || []).length);
      api(`/api/v1/cases/${encodeURIComponent(id)}/tasks`).then(d => d.items || [], () => null).then(list => { if (selectedCaseId !== id) return; $('caseStrip').innerHTML = stripHtml(c, list, networkOf); tabs.count('case', 'tasks', (list || []).filter(t => t.status === 'open').length); });
      return out;
    };
    $('caseActions').addEventListener('click', ev => {
      const go = ev.target.closest('[data-case-go]'), c = globalThis.openCaseRecord;
      if (go) { const el = $(go.dataset.caseGo); el.scrollIntoView({block: 'center'}); el.focus({preventScroll: true}); }
      if (ev.target.closest('[data-case-pdf]')) $('crPdf').click();   // the same download as in the Report part, without the way there (S13.11.01)
      if (ev.target.closest('[data-case-canvas]') && c) { const net = networkOf(c.network); if (net) { location.hash = '#flow'; openCanvas(net, c.subject_address); } else notify('The network of this case is not known, so the graph cannot be opened.', 'error'); }
    });
  });
})();
