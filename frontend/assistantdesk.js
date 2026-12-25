// AMLPro S12.21.07: the assistant page works on one chosen case. Everything it says is taken from that case's own records and from stored runs of
// the rules-based assistant; it starts no search and decides nothing. What could not be loaded is said, and is never shown as "none".
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const TABS = [['research', 'Research'], ['risk', 'Explain risk'], ['draft', 'Draft report'], ['review', 'Review']];
  const KINDS = {note: 'analyst note', fact: 'verified fact', automated: 'automated finding', unverified: 'source-backed, unverified finding', hypothesis: 'hypothesis', conclusion: 'analyst conclusion'};
  const many = (n, one, more = one + 's') => `${n} ${n === 1 ? one : more}`;
  const gone = what => `<p class="message error">${e(what)} could not be loaded, so nothing is said about it here.</p>`;
  const list = rows => `<ul class="as-list">${rows.map(r => `<li>${r}</li>`).join('')}</ul>`;
  const findings = d => (d.runs || []).flatMap(run => (run.findings || []).map(f => ({run, f})));
  const waiting = d => findings(d).filter(x => !x.f.review && x.run.status !== 'provider_failure');
  // The newest run of each wallet: older runs of the same wallet are history.
  const newest = d => (d.runs || []).filter((r, i, all) => all.findIndex(x => x.network === r.network && x.address === r.address) === i);
  // One number per cited record, the same in the text and in the list beside it.
  function citations(d) {
    const out = [];
    for (const run of newest(d)) for (const f of run.findings || []) for (const id of f.evidence_ids || []) {
      const x = (run.evidence || []).find(y => y.id === id); let known = out.find(c => c.run === run.id && c.id === id);
      if (x && !known) out.push(known = {run: run.id, id, x, titles: [], no: out.length + 1});
      if (known) known.titles.push(f.title);
    }
    return out;
  }
  const cite = (all, run, f) => (f.evidence_ids || []).map(id => all.find(c => c.run === run.id && c.id === id)).filter(Boolean).map(c => `<sup class="mono">[${c.no}]</sup>`).join(' ');

  function researchHtml(d) {
    const c = d.case, kinds = {}, all = citations(d);
    for (const n of c.notes || []) kinds[n.kind || 'note'] = (kinds[n.kind || 'note'] || 0) + 1;
    const files = (c.evidence_files || []).filter(f => !f.deleted_at).length, held = Object.entries(kinds).map(([k, n]) => many(n, KINDS[k] || k)).concat(many(files, 'evidence file'), many((c.evidence || []).length, 'evidence reference'));
    const links = !d.links ? gone('The list of linked wallets and transactions') : d.links.length ? list(d.links.slice(0, 8).map(l => `${e(l.kind)} ${l.kind === 'wallet' ? addrLink(l.network, l.reference) : l.kind === 'transaction' ? txLink(l.network, l.reference) : `<span class="mono">${e(l.reference)}</span>`}${l.note ? ` <span class="hint">${e(l.note)}</span>` : ''}`)) + (d.links.length > 8 ? `<p class="hint">+${d.links.length - 8} more in the case</p>` : '') : '<p class="hint">No wallet, transaction or investigation is linked.</p>';
    const runs = !d.runs ? gone('The history of assistant runs') : !d.runs.length ? '<p>The assistant has not been run in this case, so it has said nothing about these wallets.</p>' : newest(d).map(run =>
      `<h4>${addrLink(run.network, run.address)} <span class="hint">${e(fmtTime(run.created_at))}</span></h4>` + (run.status === 'provider_failure' ? `<p class="message error">${e(run.status_note)}</p>` : (run.findings || []).length ? list(run.findings.map(f => `<b>${e(f.title)}</b> ${cite(all, run, f)}<br><span class="hint">${e(f.why)} · confidence ${e(f.confidence)} · ${f.review ? e(f.review.decision) + ' by an analyst' : 'waits for an analyst'}</span>`))
        : `<p>${e(run.status_note || 'No indicator was triggered in the retrieved sample. This is not a clean result for the wallet.')}</p>`)).join('');
    return `<h3>What the case holds</h3><p>${e(held.join(', '))}.</p>${links}<h3>What the assistant found</h3>${runs}<p><button type="button" class="link" data-as-open="caWallet">${d.runs?.length ? 'Run it again in the case' : 'Run it in the case'}</button></p>`;
  }

  function riskHtml(d) {
    if (!d.risk) return gone('The saved risk assessments');
    const rows = d.risk.map(g => {
      const h = g.history || {}, who = g.link_kind === 'transaction' ? txLink(g.network, g.subject_id) : addrLink(g.network, g.subject_id), a = (h.items || [])[0];
      if (!Array.isArray(h.items)) return `${who}: the history is not available. ${e(h.detail || '')}`;
      if (!a) return `${who}: <span class="badge">not assessed</span> No assessment is saved, so the risk is not known. That is not the same as low.`;
      const parts = a.factors || [], f = (a.findings || []).map(x => x.text).concat(a.overrides || [], parts.filter(x => x.available && x.contribution > 0).map(x => x.explanation)).filter(Boolean).slice(0, 5), open = parts.filter(x => !x.available).map(x => x.factor), checks = (a.checks || []).filter(x => x.result === 'No finding').map(x => x.name);
      return `${who}: <span class="${badgeClass(a.band)}">${e(a.band)}</span> ${e(a.score)} of 100<br>${f.length ? f.map(e).join('<br>') : e(a.explanation || 'No reason is stored with this assessment.')}` +
        `<br><span class="hint">${open.length ? 'Could not be judged: ' + e(open.join(', ')) + '. ' : ''}${checks.length ? 'Checked without a finding: ' + e(checks.join(', ')) + '. ' : ''}${e(a.methodology_version)} · ${e(fmtTime(a.created_at))} · ${many(h.items.length, 'saved assessment')}${a.expired ? ' · <b>out of date, assess again</b>' : ''}</span>${parts.length ? `<details><summary>What the score is made of</summary>${globalThis.riskViz?.waterfall(a) || ''}</details>` : ''}`;
    });
    return `<h3>Why these wallets and transactions have their level</h3>${rows.length ? list(rows) : '<p>No wallet or transaction with a saved assessment is linked to this case, so its risk is not known. That is not the same as low.</p>'}<p class="hint">Each level belongs to one wallet or transaction. AMLPro does not calculate a level for a whole case.</p>`;
  }

  function draftHtml(d) {
    const out = d.handover ? globalThis.caseAiUx.handoverHtml(d.handover) : d.handoverError ? `<p class="message error">${e(d.handoverError)}</p>` : '';
    return `<h3>Facts for the report</h3><p>Puts the recorded facts, the open questions and what is not established in one place, each with its source. It reads stored records only, and the audit log keeps that you asked for it.</p>` +
      `<div class="formrow"><button type="button" class="btn secondary" data-as-draft>${d.handover ? 'Read the records again' : 'Put the facts together'}</button><button type="button" class="btn secondary" data-as-open="crPreviewBtn">Open the case report</button></div>${out}`;
  }

  function reviewHtml(d) {
    if (!d.runs) return gone('The history of assistant runs');
    const all = findings(d), left = waiting(d), done = all.filter(x => x.f.review);
    if (!all.length) return '<h3>Findings to decide on</h3><p>There is no assistant finding in this case yet.</p>';
    return `<h3>Findings to decide on</h3>${left.length ? list(left.slice(0, 12).map(({run, f}) => `<b>${e(f.title)}</b><br><span class="hint">${e(run.network)} · ${e(short(run.address))} · confidence ${e(f.confidence)} · ${e(f.confidence_basis || '')}</span>${(f.alternative_explanations || []).length ? `<br><span class="hint">It could also be: ${e(f.alternative_explanations.join('; '))}</span>` : ''}`)) : '<p>Every finding has been decided on.</p>'}` +
      (done.length ? `<h3>Decided</h3>${list(done.slice(0, 12).map(({f}) => `<b>${e(f.title)}</b> <span class="tag">${e(f.review.decision)}</span><br><span class="hint">${e(f.review.by)} · ${e(fmtTime(f.review.at))}${f.review.reason ? ' · ' + e(f.review.reason) : ''}</span>`))}` : '');
  }

  const stepsHtml = (plan, canEdit) => `<div class="sectionhead"><h3>Next checks</h3><span class="tag">SUGGESTIONS</span></div>${!plan ? gone('The suggested checks') : plan.length ? list(plan.slice(0, 6).map((s, i) => `${e(s.step)}<br><span class="hint">${e(s.why)} · ${e(s.tool)}</span>${canEdit ? ` <button type="button" class="link" data-as-task="${i}" aria-label="Add as a task: ${e(s.step)}">Add as a task</button>` : ''}`)) : '<p>The fixed rules suggest nothing more. That does not mean the case is complete.</p>'}`;

  function approvalHtml(d) {
    const n = waiting(d).length;
    return `<div class="notice as-approval"><div><b>A person decides</b><br><span>${!d.runs ? 'It is not known how many findings wait for a decision.' : n ? `${many(n, 'assistant finding')} ${n === 1 ? 'waits' : 'wait'} for a decision. Nothing enters the case until someone accepts it.` : 'No assistant finding waits for a decision.'}</span></div>` +
      `<div class="formrow">${n ? '<button type="button" class="btn secondary" data-as-open="caCard">Decide in the case</button>' : ''}<button type="button" class="btn" data-as-open="crPreviewBtn">Create report</button></div></div>`;
  }

  function deskHtml(s) {
    const d = s.data;
    if (s.error) return `<div class="message error">${e(s.error)}</div>`;
    if (!s.id) return '<div class="ds-empty">Choose an investigation. The assistant then shows what its records say, why each wallet has its risk level, what to check next and what waits for your decision.</div>';
    if (!d) return `<div class="ds-empty" role="status">Reading the records of the case…</div>`;
    const c = d.case, n = waiting(d).length, body = {research: researchHtml, risk: riskHtml, draft: draftHtml, review: reviewHtml}[s.tab];
    return `<div class="sectionhead"><div><h2>${e(c.title)}</h2><small class="mono">${e(c.id)}</small></div><button type="button" class="btn secondary sm" data-dash-case="${e(c.id)}">Open case</button></div>` +
      `<p class="hint"><span class="${badgeClass(String(c.priority || '').replace(/^./, x => x.toUpperCase()))}">${e(c.priority || 'no priority')}</span> ${e(String(c.status).replace(/_/g, ' '))} · ${c.subject_address ? e(short(c.subject_address)) : 'no subject wallet'} · updated ${e(fmtTime(c.updated_at))}</p>` +
      `<nav class="ds-tabs pt-tabs" aria-label="What the assistant shows">${TABS.map(([k, l]) => `<button type="button" data-as-tab="${k}"${k === s.tab ? ' class="active" aria-current="true"' : ''}>${l}${k === 'review' && n ? ` <span class="ds-count">${n}</span>` : ''}</button>`).join('')}</nav>` +
      `<div class="as-answer">${body(d)}</div>${stepsHtml(d.plan, c.can_edit !== false)}${approvalHtml(d)}`;
  }

  function citedHtml(s) {
    if (!s.data) return '<p class="hint">The records behind the findings of a chosen case are listed here.</p>';
    if (!s.data.runs) return gone('The cited records');
    const all = citations(s.data);
    if (!all.length) return '<p class="hint">No finding of this case cites a transaction yet.</p>';
    return `<ol class="as-list">${all.slice(0, 10).map(({x, titles}) => `<li>${txLink(x.network, x.tx_hash)}<br><span class="hint">${e(x.source || 'source not stored')}${x.timestamp ? ' · on chain ' + e(fmtTime(x.timestamp)) : ''} · retrieved ${x.retrieved_at ? e(fmtTime(x.retrieved_at)) : 'at an unknown time'}<br>For: ${e([...new Set(titles)].join('; '))}</span></li>`).join('')}</ol>${all.length > 10 ? `<p class="hint">+${all.length - 10} more in the case</p>` : ''}`;
  }

  function coverageHtml(s) {
    const rows = s.data ? newest(s.data).filter(r => r.status !== 'provider_failure').map(r => `${e(short(r.address))}: ${r.coverage?.transfers_analysed == null ? 'the number of transfers read is not stored' : many(+r.coverage.transfers_analysed, 'transfer') + ' read'}, ${r.coverage?.complete_history ? 'the full history' : 'not the full history'}${(r.withheld || []).length ? `; ${many(r.withheld.length, 'statement')} left out because the record behind it was missing` : ''}`) : [];
    return rows.length ? list(rows) : '';
  }
  const S = {id: '', data: null, error: '', tab: 'research', user: ''};
  const me = () => (typeof signedInUser !== 'undefined' && signedInUser && signedInUser.email) || '';
  const own = () => { if (S.user !== me()) Object.assign(S, {id: '', data: null, error: '', tab: 'research', user: me()}); return S; };   // another person signed in: forget the case
  globalThis.assistantDesk = {deskHtml, citedHtml, coverageHtml, researchHtml, riskHtml, reviewHtml, desk: () => deskHtml(own()), cited: () => citedHtml(own()), coverage: () => coverageHtml(own()), chosen: () => own().id};

  document.addEventListener('DOMContentLoaded', () => {
    let ticket = 0;
    const at = id => document.getElementById(id);
    function paint(focus) {
      if (!at('asDesk')) return;
      at('asDesk').innerHTML = deskHtml(S); at('asCited').innerHTML = citedHtml(S); at('asCoverage').innerHTML = coverageHtml(S);
      for (const b of document.querySelectorAll('[data-as-case]')) b.setAttribute('aria-pressed', String(b.dataset.asCase === S.id));
      if (focus) at('asDesk').querySelector(focus)?.focus({preventScroll: true});
    }
    async function choose(id) {
      const mine = ++ticket, base = '/api/v1/cases/' + encodeURIComponent(id), quiet = p => p.then(x => x, () => null);
      own(); Object.assign(S, {id, data: null, error: ''}); paint();
      try {
        const [c, links, runs, plan, risk] = await Promise.all([api(base), quiet(api(base + '/links')), quiet(api(base + '/assistant/runs')), quiet(api(base + '/copilot-plan')), quiet(api(`/api/v1/risk-rules/history/case/${encodeURIComponent(id)}/history`))]);
        if (mine !== ticket) return;
        S.data = {case: c, links: links && links.items, runs: runs && runs.items, plan: plan && plan.steps, risk: risk && risk.items};
      } catch (err) { if (mine !== ticket) return; S.error = err.message; }
      paint();
      if (at('asDesk') && at('asDesk').getBoundingClientRect().top > innerHeight * .6) at('asDesk').scrollIntoView({block: 'start'});   // on a phone the result stands far below the list
    }
    // "Open in the case": the case opens first, then the page goes to the part that does the work.
    async function openAt(id, target) { location.hash = '#cases'; await openCase(id); const el = at(target); if (el && selectedCaseId === id) { el.scrollIntoView({block: 'center'}); el.focus({preventScroll: true}); } }
    document.addEventListener('click', async ev => {
      const pick = ev.target.closest('[data-as-case]'), tab = ev.target.closest('[data-as-tab]'), open = ev.target.closest('[data-as-open]'), draft = ev.target.closest('[data-as-draft]'), task = ev.target.closest('[data-as-task]'), tool = ev.target.closest('a[data-as-step]');
      if (pick) choose(pick.dataset.asCase);
      if (tab) { S.tab = tab.dataset.asTab; paint(`[data-as-tab="${S.tab}"]`); }
      if (open && S.id) openAt(S.id, open.dataset.asOpen);
      if (draft && S.data) {
        const d = S.data, id = S.id; draft.disabled = true; draft.textContent = 'Reading the records…';
        try { d.handover = await api(`/api/v1/case-ai/${encodeURIComponent(id)}/handover`); d.handoverError = ''; } catch (err) { d.handoverError = err.message; }
        if (S.id === id) paint('[data-as-draft]');
      }
      if (task && S.data) {
        const step = S.data.plan[+task.dataset.asTask]; task.disabled = true;
        try { await api(`/api/v1/cases/${encodeURIComponent(S.id)}/tasks`, {method: 'POST', body: JSON.stringify({title: step.step.slice(0, 300)})}); task.textContent = 'Added to the tasks of the case'; notify('Task added to the case', 'success'); }
        catch (err) { task.disabled = false; notify(err.message, 'error'); }
      }
      // A task of the list takes the wallet of the chosen case along. It fills the form and starts nothing.
      const c = S.data && S.data.case;
      if (tool && c && c.subject_address) {
        const net = NETS.find(n => [n.id, n.name, n.symbol].some(x => String(x || '').toLowerCase() === String(c.network || '').toLowerCase()));
        if (tool.dataset.asStep === 'case') { ev.preventDefault(); openAt(c.id, 'crPreviewBtn'); }
        else if (net && tool.dataset.asStep === 'flow') { if (!$('fcNet').options.length) fillNetworkSelect('fcNet', false); $('fcNet').value = net.id; $('fcAddr').value = $('fcNet').value === net.id ? c.subject_address : ''; }
        else if (net && globalThis.handoffUi?.go) { ev.preventDefault(); globalThis.handoffUi.go({kind: 'wallet', network: net.id, ref: c.subject_address}, tool.dataset.asStep); }
      }
    });
  });
})();
