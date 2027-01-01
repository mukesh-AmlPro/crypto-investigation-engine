// AMLPro S7.23: try another wallet risk policy on the stored scores of the organisation, and keep it as a versioned profile. Nothing is changed.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const BANDS = ['Low', 'Medium', 'High', 'Critical', 'Insufficient data'];
  const LIMITS = ['Medium', 'High', 'Critical'];
  const label = k => k.replace(/_/g, ' ');

  globalThis.riskSimulationFormHtml = function (running) {
    const w = Object.entries(running.weights).map(([k, v]) => `<label>${e(label(k))}<input type="number" min="0" max="100" step="1" required data-sim-weight="${e(k)}" value="${e(v)}"></label>`).join('');
    const b = LIMITS.map(k => `<label>${e(k)} from<input type="number" min="0.1" max="100" step="0.1" required data-sim-band="${e(k)}" value="${e(running.bands[k])}"></label>`).join('');
    return `<form id="simForm" class="mt"><fieldset><legend>Weights of the wallet factors</legend><div class="grid">${w}</div></fieldset>` +
      `<fieldset class="mt"><legend>Lower limit of each band (Low starts at 0)</legend><div class="grid">${b}</div></fieldset>` +
      '<div class="actions mt"><button class="btn" type="submit">Simulate</button><button class="btn secondary" type="reset">Back to the running policy</button></div></form>';
  };

  globalThis.riskSimulationHtml = function (d) {
    if (!d.wallets) {
      return `<p>No wallet score of the running version ${e(d.version)} is stored yet.${d.other_versions ? ` ${e(d.other_versions)} wallets were scored with an older version and are not used.` : ''}</p>`;
    }
    const counts = BANDS.map(b => [e(b), e(d.before[b] || 0), e(d.after[b] || 0)]);
    const moved = d.moved.length ? d.moved.map(m => `${e(m.wallets)} from ${e(m.from)} to ${e(m.to)}`).join('; ') + '.' : 'No wallet changes band.';
    const examples = d.examples.length ? `<h4 class="mt">Examples</h4><div class="tablewrap">${table(['Wallet', 'Network', 'Stored on', 'Now', 'With this policy'],
      d.examples.map(x => [`<code>${e(x.address)}</code>`, e(x.network), e(String(x.assessed_at).slice(0, 10)), `${e(x.from)} <span class="hint">(${e(x.score_before ?? '-')})</span>`, `${e(x.to)} <span class="hint">(${e(x.score_after ?? '-')})</span>`]))}</div>` : '';
    return (d.partial ? '<p class="hint"><b>Only the newest records were read.</b></p>' : '') +
      `<p><b>${e(d.wallets)}</b> wallets of version ${e(d.version)}: ${e(d.same_band)} keep their band. ${moved}</p>` +
      `<div class="tablewrap">${table(['Band', 'Running policy', 'This policy'], counts)}</div>` + examples +
      `<p class="hint">Check: ${e(d.reproduced.same_band)} stored bands reproduced, ${e(d.reproduced.different_band)} not. ${e(d.reproduced.note)}</p>` +
      (d.uncertain ? `<p class="hint"><b>${e(d.uncertain)} uncertain.</b> ${e(d.uncertain_note)}</p>` : '') +
      (d.other_versions || d.unreadable ? `<p class="hint">Not used: ${e(d.other_versions)} wallets scored with another version, ${e(d.unreadable)} unreadable records.</p>` : '') +
      `<p class="hint">${e(d.note)}</p>`;
  };

  globalThis.riskSimulationPolicy = function (form) {
    const weights = {}, bands = {};
    form.querySelectorAll('[data-sim-weight]').forEach(i => { weights[i.dataset.simWeight] = Number(i.value); });
    form.querySelectorAll('[data-sim-band]').forEach(i => { bands[i.dataset.simBand] = Number(i.value); });
    return {candidate: {weights, bands}};
  };

  // Saved profiles (S7.23): named, versioned policies of the organisation. Saving never changes how AMLPro scores.
  globalThis.riskProfileSaveHtml = function () {
    return '<form id="simSave" class="mt"><fieldset><legend>Save this policy as a profile of your organisation</legend><div class="grid">' +
      '<label>Name<input id="simSaveName" required minlength="3" maxlength="80" autocomplete="off"></label>' +
      '<label>Why this policy<input id="simSaveNote" required minlength="5" maxlength="1000" autocomplete="off"></label></div>' +
      '<p class="hint">The same name saves a new version; older versions are kept. Saving does not change how AMLPro scores.</p>' +
      '<div class="actions"><button class="btn secondary" type="submit">Save profile</button></div></fieldset></form><div id="simSaveOut" aria-live="polite"></div>';
  };

  globalThis.riskProfilesHtml = function (d) {
    const rows = d.profiles || [];
    if (!rows.length) return `<p class="hint">No saved profile yet. ${e(d.note || '')}</p>`;
    return `<div class="tablewrap">${table(['Profile', 'Version', 'Saved', 'By', 'Model version', ''], rows.map(p => [
      e(p.name), e(p.version), e(String(p.updated_at).slice(0, 10)), e(p.updated_by), e(p.saved_with_version),
      `<button class="btn secondary" type="button" data-prof-run="${e(p.id)}" data-prof-version="${e(p.version)}">Run</button> ` +
      `<button class="btn secondary" type="button" data-prof-versions="${e(p.id)}">Versions</button>`]))}</div><p class="hint">${e(d.note || '')}</p>`;
  };

  globalThis.riskProfileVersionsHtml = function (d) {
    const change = c => `${e(c.part === 'bands' ? c.name + ' from' : c.name.replace(/_/g, ' '))} ${e(c.from ?? '-')} → ${e(c.to)}`;
    return `<h4 class="mt">${e(d.name)}: versions</h4><div class="tablewrap">${table(['Version', 'Saved', 'By', 'Why', 'Changed', 'Fingerprint', ''], d.versions.map(v => [
      e(v.version), e(String(v.created_at).slice(0, 10)), e(v.created_by), e(v.note),
      v.changes && v.changes.length ? v.changes.map(change).join('; ') : (v.version === 1 ? 'first version' : 'no change'),
      `<code>${e(String(v.policy_sha256).slice(0, 12))}</code>`,
      `<button class="btn secondary" type="button" data-prof-run="${e(d.id)}" data-prof-version="${e(v.version)}">Run</button>`]))}</div>`;
  };

  globalThis.riskProfileRunHtml = function (d) {
    const p = d.profile || {};
    const model = p.same_model_version ? '' : ` Saved with model version ${e(p.saved_with_version)}; the running version is ${e(d.version)}.`;
    return `<p><b>Profile ${e(p.name)}, version ${e(p.version)}</b> <span class="hint">(policy fingerprint <code>${e(String(p.policy_sha256 || '').slice(0, 12))}</code>)</span>.${model}</p>` +
      globalThis.riskSimulationHtml(d);
  };

  document.addEventListener('DOMContentLoaded', () => {
    const at = $('driftCard') || $('brCard');
    if (!at) return;
    at.insertAdjacentHTML('afterend', '<div class="card mt" id="simCard"><div class="sectionhead"><div><h2>Try another policy</h2><small>Which stored wallet scores of your organisation would change band with other weights or band limits. Nothing is changed.</small></div><button class="btn secondary" type="button" id="simBtn">Open</button></div><div id="simFormOut"></div><div id="simOut" aria-live="polite"></div></div>');
    const run = async body => {
      $('simOut').innerHTML = '<p class="hint">Simulating…</p>';
      try {
        const d = await api('/api/v1/risk-models/awrm/simulate', {method: 'POST', body: JSON.stringify(body)});
        if (!$('simForm')) {
          $('simFormOut').innerHTML = globalThis.riskSimulationFormHtml(d.running) + globalThis.riskProfileSaveHtml() +
            '<h3 class="mt">Saved profiles</h3><div id="profList"></div><div id="profVersions"></div>';
          $('simForm').addEventListener('submit', ev => { ev.preventDefault(); run(globalThis.riskSimulationPolicy(ev.target)); });
          $('simSave').addEventListener('submit', saveProfile);
          $('simFormOut').addEventListener('click', profileClick);
          loadProfiles();
        }
        $('simOut').innerHTML = globalThis.riskSimulationHtml(d);
      } catch (err) { $('simOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    };
    const loadProfiles = async () => {
      try { $('profList').innerHTML = globalThis.riskProfilesHtml(await api('/api/v1/risk-models/profiles')); }
      catch (err) { $('profList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    };
    const saveProfile = async ev => {
      ev.preventDefault();
      const policy = globalThis.riskSimulationPolicy($('simForm')).candidate;
      try {
        const d = await api('/api/v1/risk-models/profiles', {method: 'POST', body: JSON.stringify({name: $('simSaveName').value, note: $('simSaveNote').value, policy})});
        $('simSaveOut').innerHTML = `<div class="message">Saved ${e(d.name)}, version ${e(d.version)}.</div>`;
        loadProfiles();
      } catch (err) { $('simSaveOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
    };
    const profileClick = async ev => {
      const b = ev.target.closest('button[data-prof-run],button[data-prof-versions]');
      if (!b) return;
      b.disabled = true;
      try {
        if (b.dataset.profRun) {
          $('simOut').innerHTML = '<p class="hint">Running the saved profile…</p>';
          const d = await api(`/api/v1/risk-models/profiles/${encodeURIComponent(b.dataset.profRun)}/versions/${encodeURIComponent(b.dataset.profVersion)}/simulate`, {method: 'POST'});
          $('simOut').innerHTML = globalThis.riskProfileRunHtml(d);
        } else {
          $('profVersions').innerHTML = globalThis.riskProfileVersionsHtml(await api(`/api/v1/risk-models/profiles/${encodeURIComponent(b.dataset.profVersions)}`));
        }
      } catch (err) { (b.dataset.profRun ? $('simOut') : $('profVersions')).innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { b.disabled = false; }
    };
    $('simBtn').addEventListener('click', async () => {
      $('simBtn').disabled = true;
      try { await run({}); } finally { $('simBtn').disabled = false; }
    });
  });
})();
