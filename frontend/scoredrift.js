// AMLPro S7.18.01: stored wallet scores by month and model version.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  globalThis.scoreDriftHtml = function (d) {
    if (!d.groups.length) return '<p>No wallet score is stored yet.</p>';
    const bands = [...new Set(d.groups.flatMap(g => Object.keys(g.bands)))], share = (g, b) => `${e(g.bands[b] || 0)} <span class="hint">(${Math.round(100 * (g.bands[b] || 0) / g.wallets)}%)</span>`;
    return (d.partial ? '<p class="hint"><b>Only the newest records were read.</b></p>' : '') + (d.groups_omitted ? `<p class="hint">${e(d.groups_omitted)} older rows are not shown.</p>` : '') +
      `<div class="tablewrap">${table(['Month', 'Model version', 'Wallets', ...bands, 'Against the row above'], d.groups.map((g, i) => [e(g.month), e(g.version), e(g.wallets), ...bands.map(b => share(g, b)),
        !g.change_points ? (i ? '<span class="hint">too few wallets</span>' : '') : g.large_change ? `<span class="tag plan">Large change</span><br><span class="hint">${Object.entries(g.change_points).filter(([, v]) => v).map(([b, v]) => `${e(b)} ${v > 0 ? '+' : ''}${e(v)}`).join(', ')}</span>` : 'small change']))}</div>` +
      (d.same_wallets.length ? '<h4 class="mt">The same wallets after a change of the model</h4>' + d.same_wallets.map(s => `<p>${e(s.from_version)} → ${e(s.to_version)}: ${e(s.wallets)} checked again, ${e(s.same_band)} kept their band.${s.moved.length ? ' ' + s.moved.map(m => `${e(m.wallets)} from ${e(m.from)} to ${e(m.to)}`).join('; ') + '.' : ''}</p>`).join('') : '<p class="hint">No wallet was checked again after a change of the model.</p>') +
      `<p class="hint">${e(d.note)}</p>`;
  };
  document.addEventListener('DOMContentLoaded', () => {
    const at = $('brCard');
    if (!at) return;
    at.insertAdjacentHTML('afterend', '<div class="card mt" id="driftCard"><div class="sectionhead"><div><h2>Score changes over time</h2><small>Stored wallet scores of your organisation by month and model version</small></div><button class="btn secondary" type="button" id="driftBtn">Show</button></div><div id="driftOut" aria-live="polite"></div></div>');
    $('driftBtn').addEventListener('click', async () => {
      $('driftBtn').disabled = true;
      try { $('driftOut').innerHTML = globalThis.scoreDriftHtml(await api('/api/v1/risk-models/drift')); }
      catch (err) { $('driftOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { $('driftBtn').disabled = false; }
    });
  });
})();
