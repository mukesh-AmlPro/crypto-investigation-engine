// AMLPro S7.23: the cards of the wallet and the transaction risk model. What the card says is read from the scoring code, the stored benchmarks and the
// stored decisions; this page adds no figure. What was not measured is said, and a version without a decision is never shown as approved.
'use strict';
(function () {
  const e = s => escapeHtml(s), low = s => String(s ?? '').replace(/_/g, ' ').toLowerCase(), pct = v => v == null ? '—' : `${v}%`;
  const wrap = html => `<div class="tablewrap">${html}</div>`, part = (title, body, open = false) => `<details class="mt"${open ? ' open' : ''}><summary><b>${e(title)}</b></summary>${body}</details>`;
  const bandText = b => b.map((x, i) => `${e(x.band)} from ${e(x.from)}${i ? ` to under ${e(b[i - 1].from)}` : ''}`).join(' · ');

  function decisionHtml(m) {
    const d = m.decision, word = {approved: ['b-ok', 'Approved'], rejected: ['b-bad', 'Rejected'], retired: ['b-warn', 'Retired']};
    return d ? `<p><span class="badge ${(word[d.status] || [''])[0]}">${e((word[d.status] || ['', d.status])[1])}</span> by ${e(d.decided_by)}, ${e(fmtTime(d.decided_at))}<br>${e(d.note)}</p>`
      : '<p><span class="badge b-warn">No decision stored</span> Nobody has recorded an approval of this running version.</p>';
  }
  function minimumsHtml(m) {
    const used = [...new Set(m.label_minimums.flatMap(x => Object.keys(x.minimums)))];
    return wrap(table(['Label category', ...used.map(k => low(k).replace(/^./, c => c.toUpperCase()))], m.label_minimums.map(x => [e(low(x.category).replace(/-/g, ' ')), ...used.map(k => x.minimums[k] ? e(x.minimums[k]) : 'none')])));
  }
  // S7.23 (R14): how much the golden bands rest on each weight. Old stored files without the measurement say so.
  function weightsHtml(w) {
    if (!w || !Array.isArray(w.factors)) return '<p>How the bands depend on the weights: not measured for this version.</p>';
    const ids = list => list.length ? list.map(e).join(', ') : 'none', fixed = w.set_by_minimum_rule || [], none = w.insufficient_data || [];
    const cell = v => v.band_changed.length ? `<b>${e(v.band_changed.length)}</b> (${ids(v.band_changed)})` : '0', moved = w.factors.some(f => f.variants.some(v => v.band_changed.length));
    return `<h4>Weight sensitivity on the ${e(w.cases)} golden cases</h4><p>${moved ? 'Changing one weight moves the band of some cases; they are named in the table.' : 'Changing any single weight by up to half moves no band.'} ` +
      `${e(fixed.length)} of ${e(w.cases)} bands are set by a minimum-score rule, which no weight changes (${ids(fixed)}); ${e(none.length)} ${none.length === 1 ? 'is' : 'are'} insufficient data (${ids(none)}).</p>` +
      wrap(table(['Factor', 'Weight', ...w.changes_percent.map(c => `Cases whose band moves at ${c > 0 ? '+' : ''}${c}%`), 'Largest score change (points)'],
        w.factors.map(f => [e(low(f.factor)), e(f.weight), ...f.variants.map(cell), e(Math.max(...f.variants.map(v => v.largest_score_change)))]))) +
      (w.factors.some(f => f.variants.some(v => v.outside_expected.length)) ? `<p class="message error">Some changes take a case out of its written-down band: ${w.factors.flatMap(f => f.variants.filter(v => v.outside_expected.length).map(v => `${e(low(f.factor))} ${v.change_percent > 0 ? '+' : ''}${e(v.change_percent)}% (${ids(v.outside_expected)})`)).join('; ')}.</p>` : '') +
      `<p class="hint">${e(w.note)} Source: ${e(w.source)}</p>`;
  }
  function measuredHtml(m, d) {
    if (!d) return '<p class="message error">The stored measurements could not be read, so nothing is said about them here.</p>';
    const own = (m.model === 'AWRM' ? d.wallet_version : d.transaction_version) === m.version, old = own ? '' : `<p class="message error">These figures were collected for ${e(m.model === 'AWRM' ? d.wallet_version : d.transaction_version)} and not for the running version.</p>`;
    const s = d.synthetic, synthetic = wrap(table(['Check on made-up data', 'Found', 'Missed', 'False alarms', 'Correctly quiet'], Object.entries(s.results).map(([k, v]) => [e(low(k)), e(v.true_positive), e(v.false_negative), e(v.false_positive), e(v.true_negative)]))) +
      (s.tricks.some(t => t.caught < t.tries) ? `<p>Tricks that were not always caught: ${s.tricks.filter(t => t.caught < t.tries).map(t => `${e(t.trick)} (${e(t.caught)} of ${e(t.tries)})`).join('; ')}.</p>` : '') + `<p class="hint">${e(s.note)} Run ${e(fmtTime(s.run_at))}. Source: ${e(s.source)}</p>`;
    if (m.model !== 'AWRM') return old + '<p>There is no measurement of this model against real, checked transactions. The checks on made-up data below test the sanctions screening that it uses.</p>' + synthetic;
    const g = d.golden, t = d.theft_signals;
    return old + `<p><b>${e(g.in_expected_band)} of ${e(g.cases)}</b> made-up situations land in the band that was written down before. <span class="hint">Source: ${e(g.source)}</span></p>` + synthetic +
      d.behaviour.map(b => `<h4>Behaviour patterns on ${e(typeof netName === 'function' ? netName(b.network) : b.network)}: ${e(b.wallets.sanctioned)} sanctioned and ${e(b.wallets.ordinary)} ordinary wallets</h4>` + wrap(table(['Pattern', 'Sanctioned wallets', 'Ordinary wallets'], Object.entries(b.rules).map(([k, v]) => [e(low(k)), pct(v.sanctioned_percent), pct(v.ordinary_percent)]))) + `<p class="hint">${e(b.note)} Run ${e(fmtTime(b.run_at))}. Source: ${e(b.source)}</p>`).join('') +
      weightsHtml(d.weight_sensitivity) +
      `<p>Signals for theft wallets: ${t.wallets_read ? `${e(t.wallets_read)} wallet histories were read.` : `not measured. No history could be read (${e(t.wallets_without_answer)} wallets without an answer).`} <span class="hint">Source: ${e(t.source)}</span></p>`;
  }
  function cardHtml(m, admin) {
    const wallet = m.model === 'AWRM';
    return `<article class="card mt" aria-label="${e(m.name)}"><div class="sectionhead"><div><h3>${e(m.name)}</h3><small class="mono">${e(m.model)} · ${e(m.version)}</small></div></div>${decisionHtml(m)}<p>${e(m.method)}</p><p>${bandText(m.bands)}</p>` +
      part('What goes in', wallet ? wrap(table(['Factor', 'Weight', 'How it is scored, 0 to 100'], m.factors.map(f => [e(f.name), `${e(f.weight)}%`, e(f.how)]))) : `<ul>${m.inputs.map(x => `<li>${e(x)}</li>`).join('')}</ul>`, true) +
      part('Minimum scores', (wallet ? `<ul>${m.minimum_rules.map(x => `<li>${e(x)}</li>`).join('')}</ul>` : wrap(table(['Finding', 'Check', 'Score', 'Band'], m.findings.map(f => [e(f.finding), e(f.check), e(f.score), e(f.band)])))) + `<p>A label on ${wallet ? 'the wallet' : 'a sender or receiver'} sets at least this score, by category and by who says so:</p>${minimumsHtml(m)}`) +
      part('What was measured', measuredHtml(m, m.measured)) +
      part('Known errors and limits', `<ul>${m.known_errors.map(x => `<li>${e(x.text)} <span class="hint">${e(x.source)}</span></li>`).join('')}${m.limitations.map(x => `<li>${e(x)}</li>`).join('')}</ul>${m.not_checked ? `<p>${e(m.not_checked)}</p>` : ''}`, true) +
      part('Versions', wrap(table(['Version', 'Date', 'What changed'], m.history.map(h => [e(h.version), e(h.date), e(h.change)])))) +
      (admin ? `<form class="formrow mt" data-rm-form="${e(m.model)}" data-version="${e(m.version)}"><select class="field" name="status" aria-label="Decision on ${e(m.version)}"><option value="">Your decision</option><option value="approved">Approve</option><option value="rejected">Reject</option><option value="retired">Retire</option></select><input class="field" name="note" minlength="5" maxlength="1000" required placeholder="Why, and on what evidence" aria-label="Reason" style="flex:1;min-width:200px"><button class="btn secondary" type="submit">Record decision</button></form>` : '') + '</article>';
  }
  const html = (d, admin) => `<p class="hint">${e(d.note)}</p>${d.models.map(m => cardHtml(m, admin)).join('')}${d.activations.length ? part('All recorded decisions', wrap(table(['When', 'Version', 'Decision', 'Reason', 'By'], d.activations.map(a => [e(fmtTime(a.decided_at)), e(a.version), e(a.status), e(a.note), e(a.decided_by)])))) : ''}`;
  globalThis.riskModelsUi = {html, cardHtml, measuredHtml, decisionHtml, weightsHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const card = $('rmCard'), out = $('rmOut');
    if (!card) return;
    let loaded = false;
    async function load() {
      loaded = true; out.innerHTML = '<p class="hint" role="status">Reading the model cards…</p>';
      try { out.innerHTML = html(await api('/api/v1/risk-models'), signedInUser?.role === 'super_admin'); }
      catch (err) { loaded = false; out.innerHTML = `<div class="message error">The model cards could not be read. ${e(err.message)}</div>`; }
    }
    new MutationObserver(() => { if (!loaded && !card.classList.contains('pt-off') && signedInUser) load(); }).observe(card, {attributes: true, attributeFilter: ['class']});
    out.addEventListener('submit', async ev => {
      const f = ev.target.closest('[data-rm-form]'); if (!f) return;
      ev.preventDefault();
      if (!f.elements.status.value) { notify('Choose approve, reject or retire', 'error'); return; }
      try { await api('/api/v1/risk-models/decisions', {method: 'POST', body: JSON.stringify({model: f.dataset.rmForm, version: f.dataset.version, status: f.elements.status.value, note: f.elements.note.value.trim()})}); notify('Your decision is recorded', 'success'); load(); }
      catch (err) { notify(err.message, 'error'); }
    });
  });
})();
