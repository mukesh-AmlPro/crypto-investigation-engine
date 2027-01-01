// AMLPro S12.16.01, S12.16.02: what is finished, what a person still has to check and what is open, from the tracker copy of this version.
// Nothing becomes accepted here by itself; a decision needs a person, a reason and a fresh sign-in, and it is shown as old when the entry changes.
'use strict';
(function () {
  const e = s => escapeHtml(s), API = '/api/v1/admin/release-register', PULL = 'https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/';
  const NEED = {none: ['b-ok', 'Accepted'], person: ['b-warn', 'A person checks'], waiting: ['b-bad', 'Waits'], work: ['', 'Work open']};
  const DECIDED = {accepted: 'Accepted', not_accepted: 'Not accepted'};
  const tile = (v, label, mark = '') => `<div class="ds-kpi"><div><span class="ds-kpi-label">${e(label)}</span><span class="ds-kpi-value"${mark}>${e(v)}</span></div></div>`;
  const needBadge = n => `<span class="badge ${(NEED[n] || ['', ''])[0]}">${e((NEED[n] || ['', n])[1])}</span>`;
  const decisionHtml = x => {
    const d = x.decision, form = `<button type="button" class="btn secondary sm" data-relr-open="${e(x.id)}" aria-label="Decide on ${e(x.id)} ${e(x.title)}">Decide</button>`;
    return (d ? `<b>${e(DECIDED[d.decision] || d.decision)}</b><br><span class="hint">${e(d.note)}<br>${e(d.decided_by)} · ${e(fmtTime(d.decided_at))}</span>${d.entry_changed_since ? '<br><span class="badge b-warn">The entry changed since</span>' : ''}<br>` : '') + form;
  };
  const row = (x, sections = {}) => [`<b>${e(x.id)}</b>`, e(sections[x.section] || x.section), `${e(x.title)}${x.flags.length ? `<br><span class="badge b-warn">Record</span> <span class="hint">${e(x.flags.join('; '))}</span>` : ''}`, e(x.status), needBadge(x.need), e(x.next || '—'),
    x.evidence ? `<details><summary>${e(x.evidence.slice(-90).replace(/^\S*\s/, ''))}</summary><p style="overflow-wrap:anywhere">${x.evidence_length > x.evidence.length ? '… ' : ''}${e(x.evidence)}</p>${x.pull_requests.map(n => `<a class="link" href="${PULL}${e(+n)}" target="_blank" rel="noopener noreferrer">#${e(+n)}</a>`).join(' ')}</details>` : '<b>none written down</b>', decisionHtml(x)];
  // Four measures kept apart (requirements audit of 2027-01-01): none of them stands in for another.
  const metricsHtml = m => {
    if (!m) return '';
    const c = m.canonical_roadmap_completion, g = m.granular_feature_coverage, p = m.production_acceptance, l = m.commercial_launch_readiness, h = m.history;
    return `<h3>Four completion measures</h3><div class="ds-kpis">${tile(c.pct + '%', 'Canonical roadmap completion')}${tile(g.pct + '%', 'Granular feature coverage')}` +
      `${tile(p.pct + '%', 'Production acceptance')}${tile(l.pct + '%', 'Commercial launch readiness')}</div>` +
      `<p>${l.ready ? '<span class="badge b-ok">Every launch gate passes</span>' : `<span class="badge b-bad">Not launch-ready</span> ${e(l.passed)} of ${e(l.gates)} critical launch gates pass.`}</p>` +
      `<ul class="hint"><li>Canonical: weighted over ${e(c.denominator)} parents. ${e(c.definition)}</li>` +
      `<li>Features: ${e(g.numerator)} of ${e(g.denominator)} requirements implemented; ${e(g.accepted_pct)}% accepted with their own production evidence. ${e(g.definition)}</li>` +
      `<li>Production: ${e(p.numerator)} of ${e(p.denominator)} entries accepted (parents only ${e(p.parents_pct)}%). ${e(p.definition)}</li>` +
      `<li>Launch: ${e(l.definition)}</li><li>Baseline ${e(h.baseline_date)}: ${e(h.baseline_canonical_pct)}%. ${e(h.denominator_note)}</li></ul>`;
  };
  function html(d) {
    const release = d.release.filter(r => r.gaps.length);
    return `<p>Tracker of <b>${e(d.updated)}</b>, ${e(d.total)} entries. <span class="hint">${e(d.note)}</span></p>${metricsHtml(d.completion_metrics)}<div class="ds-kpis">${tile(d.need_counts.none, 'Accepted in the tracker')}${tile(d.need_counts.person, 'Built, a person has to check')}${tile(d.need_counts.work, 'Work still open')}${tile(d.need_counts.waiting, 'Waiting for a condition')}${tile(d.decided_here, 'Decided here by you', ' data-relr-count')}</div>` +
      `<h3>Before a public release</h3><p>${release.length ? `<b>${e(release.length)} of ${e(d.release.length)}</b> points have no acceptance in the tracker. This list cannot allow a release.` : 'Every point is accepted in the tracker. A release still needs your own decision.'}</p><div class="tablewrap">${table(['Topic', 'Entry', 'Status', 'What is missing'], d.release.map(r => [e(r.topic), e(r.id), e(r.status || 'unknown'), e(r.gaps.join('; ') || 'nothing')]))}</div>` +
      `<details class="mt"><summary>Put off by the owner (${e(d.deferred.length)})</summary><div class="tablewrap">${table(['Entry', 'What', 'Why', 'Before it can go on'], d.deferred.map(x => [e(x.id), e(x.title), e(x.deferred_reason), e(x.next)]))}</div></details>` +
      `<h3>All entries</h3><div class="tablewrap" id="relrTable">${table(['Entry', 'Area', 'What', 'Status', 'Next', 'Next step', 'Newest evidence', 'Your decision'], d.entries.map(x => row(x, d.sections)))}</div>`;
  }
  const formHtml = x => `<form class="formrow" data-relr-form="${e(x.id)}"><select class="field" name="decision" aria-label="Decision on ${e(x.id)}"><option value="">Choose</option><option value="accepted">Accepted</option><option value="not_accepted">Not accepted</option></select>` +
    `<textarea class="field" name="note" rows="2" minlength="10" maxlength="1000" required placeholder="What you checked and what you saw" aria-label="What you checked" style="min-width:220px"></textarea><button class="btn sm" type="submit">Save decision</button><button class="btn secondary sm" type="button" data-relr-close="${e(x.id)}">Cancel</button></form>`;
  globalThis.releaseRegisterUi = {html, row, decisionHtml, formHtml, metricsHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const card = $('relrCard'), out = $('relrOut');
    if (!card) return;
    let data = null;
    const find = id => data.entries.find(x => x.id === id);
    async function load() {
      out.innerHTML = '<p class="hint" role="status">Reading the register…</p>';
      try { data = await api(API); out.innerHTML = html(data); }
      catch (err) { data = null; out.innerHTML = `<div class="message error">The register could not be read, so nothing is said about the state of the tasks. ${e(err.message)}</div>`; }
    }
    new MutationObserver(() => { if (!data && !card.classList.contains('pt-off') && signedInUser?.role === 'super_admin') load(); }).observe(card, {attributes: true, attributeFilter: ['class']});
    $('relrRefresh').addEventListener('click', load);
    for (const f of ['csv', 'json']) $('relr' + f).addEventListener('click', () => downloadGet(`${API}/export?format=${f}`, `amlpro-release-register.${f}`).catch(err => notify(err.message, 'error')));
    out.addEventListener('click', ev => {
      const open = ev.target.closest('[data-relr-open]'), close = ev.target.closest('[data-relr-close]');
      if (open) { const td = open.closest('td'); td.innerHTML = formHtml(find(open.dataset.relrOpen)); td.querySelector('select').focus(); }
      if (close) { const td = close.closest('td'); td.innerHTML = decisionHtml(find(close.dataset.relrClose)); td.querySelector('[data-relr-open]').focus(); }
    });
    out.addEventListener('submit', async ev => {
      const f = ev.target.closest('[data-relr-form]'); if (!f) return;
      ev.preventDefault();
      const x = find(f.dataset.relrForm), decision = f.elements.decision.value;
      if (!decision) { notify('Choose accepted or not accepted', 'error'); return; }
      const button = f.querySelector('[type="submit"]'); button.disabled = true;
      try {
        const saved = await api(API + '/decisions', {method: 'POST', body: JSON.stringify({entry_id: x.id, decision, note: f.elements.note.value.trim(), version: x.version})});
        if (!x.decision) out.querySelector('[data-relr-count]').textContent = ++data.decided_here;
        x.decision = {...saved, entry_changed_since: false};
        const td = f.closest('td'); td.innerHTML = decisionHtml(x); td.querySelector('[data-relr-open]').focus(); notify(`Your decision on ${x.id} is recorded`, 'success');
      } catch (err) { button.disabled = false; notify(err.message, 'error'); }
    });
  });
})();
