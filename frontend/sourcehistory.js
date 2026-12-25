// AMLPro S10.14.04: versions of the public lists, all of them or those in use on a day.
'use strict';
(function () {
  const e = s => escapeHtml(s), when = s => e(String(s || '').slice(0, 16).replace('T', ' ')) + ' UTC', num = v => v === null || v === undefined ? '<span class="hint">not known</span>' : e(Number(v).toLocaleString('en-IN'));
  globalThis.sourceHistoryHtml = function (d) {
    const early = d.before_records ? `<p class="notice">${d.recorded_since ? 'Versions of the bundled lists are recorded only since ' + when(d.recorded_since) + '.' : 'No version of the bundled lists is recorded yet.'} Which of them was in use on ${e(d.on)} is not known.</p>` : '';
    if (!d.items.length) return early || '<p>No version is recorded.</p>';
    return early + `<p class="hint">${d.on ? 'In use at the end of ' + e(d.on) + ' (UTC).' : 'Newest change first.'}</p><div class="tablewrap">${table(['List', 'Recorded since', 'Entries', 'New', 'Gone', 'SHA-256'], d.items.map(r => [
      `${e(r.name)}<br><span class="hint">${r.kind === 'bundled' ? 'comes with AMLPro' : 'downloaded'}${r.published ? ', published ' + e(r.published) : ''}</span>`, when(r.at),
      ...(r.gone ? ['<b>no longer used</b>', '', ''] : [num(r.entries), num(r.added), num(r.removed)]), r.sha256 ? `<span class="mono" title="${e(r.sha256)}">${e(r.sha256.slice(0, 16))}…</span>` : '']))}</div>` +
      (d.more ? `<p class="hint">${e(d.more)} older versions are not shown.</p>` : '') + `<p class="hint">${e(d.note)}</p>`;
  };
  document.addEventListener('DOMContentLoaded', () => {
    const form = $('shForm');
    if (!form) return;
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const button = form.querySelector('button'), on = $('shOn').value;
      button.disabled = true;
      try { $('shOut').innerHTML = globalThis.sourceHistoryHtml(await api('/api/v1/intel/source-history' + (on ? '?on=' + encodeURIComponent(on) : ''))); }
      catch (err) { $('shOut').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
    });
  });
})();
