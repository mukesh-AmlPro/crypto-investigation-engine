// AMLPro S12.21.08: a website, IP or wallet lookup can be watched, or kept as evidence in a case, and the evidence kept so far is listed with its source.
// The lookup itself is not saved anywhere until someone does that.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const el = id => document.getElementById(id), day = v => (v ? String(v).slice(0, 10) : '');
  const SECTIONS = [['rdap', 'registration'], ['dns', 'DNS'], ['certificates', 'certificates'], ['wayback', 'web archive'], ['phishing_list', 'phishing list'], ['safebrowsing', 'Google Safe Browsing'], ['urlhaus', 'URLhaus'], ['threatfox', 'ThreatFox']];
  // What goes into the case: the facts as they were read, who said so, and what was not answered. Nothing is judged here.
  function evidence(kind, r) {
    const subject = r.domain || r.ip || r.address, asked = SECTIONS.filter(([k]) => r[k]), read = asked.filter(([k]) => r[k].status === 'ok'), missing = asked.filter(([k]) => r[k].status !== 'ok'), g = k => r[k]?.data || {}, facts = [];
    const say = (name, v) => { if (v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length)) facts.push(`${name}: ${Array.isArray(v) ? v.slice(0, 8).join(', ') : v}`); };
    if (kind === 'domain') {
      say('Registrar', g('rdap').registrar); say('Registered', day(g('rdap').created)); say('Expires', day(g('rdap').expires)); say('Name servers', g('rdap').nameservers); say('A records', g('dns').A); say('AAAA records', g('dns').AAAA);
      say('First certificate', day(g('certificates').first_seen)); say('Latest archived copy', g('wayback').snapshot_url); if (g('phishing_list').listed) say('Crypto phishing list', 'reported as ' + g('phishing_list').matched); if (g('safebrowsing').listed) say('Google Safe Browsing', 'suspected ' + (g('safebrowsing').described || []).join(', '));
      for (const f of r.flags || []) say('Automatic flag', f);
    } else if (kind === 'ip') { say('Network operator', g('rdap').network_operator); say('Network', g('rdap').network_name); say('Range', (g('rdap').range || []).join(' to ')); say('Country of registration', g('rdap').country); }
    else for (const m of (Array.isArray(g('threatfox')) ? g('threatfox') : []).slice(0, 10)) say('ThreatFox indicator', [m.malware || 'unknown malware', m.threat_type, 'first seen ' + (m.first_seen || 'unknown')].filter(Boolean).join(', '));
    const seen = r.retrieved_at || asked.map(([k]) => r[k].retrieved_at).find(Boolean);
    return {evidence_type: 'osint ' + kind, label: `Public facts about ${subject}`.slice(0, 180), reference: String(subject), description: (facts.join('\n') || 'No facts were returned.').slice(0, 5000), source: (read.map(([k]) => r[k].source).filter(Boolean).join('; ') || 'No source answered').slice(0, 300), captured_at: seen || null,
      limitations: [missing.length ? `Not answered or switched off: ${missing.map(([, n]) => n).join(', ')}. This says nothing about the website.` : '', r.note || ''].filter(Boolean).join(' ').slice(0, 3000)};
  }
  const isOsint = x => /osint|url|domain|website/i.test(String(x.evidence_type || ''));
  function tableHtml(c) {
    const rows = (c.evidence || []).filter(isOsint);
    if (!rows.length) return '<div class="ds-empty">No website or other public-source evidence is in this case. Look under Websites or Wallet mentions and choose Add to case.</div>';
    return `<div class="tablewrap"><table><thead><tr><th>Evidence</th><th>Type</th><th>Source</th><th>What was read</th><th>State</th><th>Added</th></tr></thead><tbody>${rows.map(x => `<tr><td><b>${e(x.label)}</b><br><span class="hint mono">${e(x.reference || '')}</span></td><td>${e(x.evidence_type)}</td><td>${e(x.source || 'not stated')}${x.captured_at ? `<br><span class="hint">read ${e(fmtTime(x.captured_at))}</span>` : ''}</td>` +
      `<td style="white-space:pre-line;min-width:220px">${e(String(x.description || '').slice(0, 600))}${x.limitations ? `<br><span class="hint">${e(x.limitations)}</span>` : ''}</td><td>${e(x.verification_status || 'unverified')}</td><td>${e(x.created_by)}<br><span class="hint">${e(fmtTime(x.created_at))}</span></td></tr>`).join('')}</tbody></table></div>`;
  }
  const optionsHtml = (cases, chosen, first) => `<option value="">${e(first)}</option>` + cases.map(c => `<option value="${e(c.id)}"${c.id === chosen ? ' selected' : ''}>${e(c.title)} (${e(String(c.id).slice(-8))})</option>`).join('');
  let last = null, cases = null;
  const openId = () => (typeof selectedCaseId !== 'undefined' && selectedCaseId) || '';
  async function loadCases() { try { cases = (await api('/api/v1/cases?limit=100')).items; } catch (err) { cases = null; throw err; } return cases; }
  function offer(kind, r) {
    last = {kind, r};
    if (!el('osActions')) return;
    el('osActions').innerHTML = (kind === 'domain' ? '<button class="btn secondary sm" type="button" data-os-watch>Watch this domain</button>' : '') + '<button class="btn secondary sm" type="button" data-os-keep aria-expanded="false" aria-controls="osKeep">Add to case</button><div class="formrow hidden" id="osKeep"></div>';
  }
  globalThis.osintEvidence = {offer, evidence, tableHtml, optionsHtml};

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('osEvidenceCard')) return;
    const pick = el('osEvCase'), out = el('osEvOut');
    async function showCase(id) {
      el('osEvOpen').disabled = !id;
      if (!id) { out.innerHTML = '<p class="hint">Choose a case to see its evidence from public sources.</p>'; return; }
      out.innerHTML = '<p class="hint" role="status">Reading the case…</p>';
      try { const c = await api('/api/v1/cases/' + encodeURIComponent(id)); if (pick.value === id) out.innerHTML = tableHtml(c); }
      catch (err) { if (pick.value === id) out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    }
    globalThis.osintEvidence.refreshCase = fill;
    async function fill(chosen) {
      try { pick.innerHTML = optionsHtml(await loadCases(), chosen, 'Choose a case'); await showCase(pick.value); }
      catch (err) { pick.innerHTML = '<option value="">Cases not loaded</option>'; out.innerHTML = `<div class="message error">The list of cases could not be loaded. ${e(err.message)}</div>`; }
    }
    pick.addEventListener('change', () => showCase(pick.value));
    el('osEvOpen').addEventListener('click', () => { const id = pick.value; if (id) { location.hash = '#cases'; openCase(id); } });
    new MutationObserver(() => { if (!el('osEvidenceCard').classList.contains('pt-off') && !pick.options.length) fill(openId()); }).observe(el('osEvidenceCard'), {attributes: true, attributeFilter: ['class']});
    document.addEventListener('click', async ev => {
      if (ev.target.closest('[data-os-watch]') && last) { el('dwDomain').value = last.r.domain; el('dwForm').requestSubmit(); el('dwForm').scrollIntoView({block: 'center'}); }
      const keep = ev.target.closest('[data-os-keep]'), save = ev.target.closest('[data-os-save]');
      if (keep && last) {
        const box = el('osKeep'), show = box.classList.contains('hidden');
        box.classList.toggle('hidden', !show); keep.setAttribute('aria-expanded', String(show));
        if (!show) return;
        box.innerHTML = '<span class="hint" role="status">Loading your cases…</span>';
        try { const open = (await loadCases()).filter(c => c.status !== 'closed'); box.innerHTML = open.length ? `<select class="field" id="osKeepCase" style="min-width:0;max-width:100%" aria-label="Case for this evidence">${optionsHtml(open, openId(), 'Choose a case')}</select><button class="btn sm" type="button" data-os-save>Add evidence</button>` : '<span class="hint">There is no open case. Create one under Cases first.</span>'; el('osKeepCase')?.focus(); }
        catch (err) { box.innerHTML = `<div class="message error">Your cases could not be loaded. ${e(err.message)}</div>`; }
      }
      if (save && last) {
        const id = el('osKeepCase').value; if (!id) { notify('Choose the case first', 'error'); return; }
        save.disabled = true;
        try { await api(`/api/v1/cases/${encodeURIComponent(id)}/evidence`, {method: 'POST', body: JSON.stringify(evidence(last.kind, last.r))}); notify('Added to the case as unverified evidence', 'success'); el('osKeep').classList.add('hidden'); document.querySelector('[data-os-keep]').setAttribute('aria-expanded', 'false'); document.querySelector('[data-os-keep]').focus(); await fill(id); }
        catch (err) { notify(err.message, 'error'); save.disabled = false; }
      }
    });
  });
})();
