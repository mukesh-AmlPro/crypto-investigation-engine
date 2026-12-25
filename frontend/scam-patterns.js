// AMLPro S13.2.01: counts from the public lists that ship with AMLPro.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const n = v => e(Number(v).toLocaleString('en-US'));
  const link = u => /^https:\/\//.test(u) ? `<a href="${e(u)}" rel="noopener noreferrer" target="_blank">Open the source</a>` : '';
  globalThis.scamPatternsHtml = d => `<div class="notice">${e(d.note)}</div>` + d.lists.map(l => `<section class="card"><h2 style="margin-top:0;border:0">${e(l.title)}: ${n(l.count)} ${e(l.unit)}</h2>` +
    `<p class="muted wrapany">Source: ${e(l.source)}. List date: ${e(l.date)}. Licence: ${e(l.licence)}. ${link(l.url)}${l.credit ? '<br>' + e(l.credit) : ''}</p><p><b>Limit:</b> ${e(l.limit)}</p><div class="tables">` +
    l.tables.map(t => `<div><table><caption>${e(t.title)}</caption><thead><tr><th scope="col">Name</th><th scope="col">Count</th></tr></thead><tbody>${t.rows.map(r => `<tr><td>${e(r.name)}</td><td>${n(r.count)}</td></tr>`).join('')}</tbody></table>${t.note ? `<p class="muted">${e(t.note)}</p>` : ''}</div>`).join('') + '</div></section>').join('');
  const box = document.getElementById('spOutPublic');
  if (box) fetch('/api/v1/public/scam-patterns', {credentials: 'omit'}).then(r => { if (!r.ok) throw new Error(); return r.json(); }).then(d => { box.innerHTML = globalThis.scamPatternsHtml(d); })
    .catch(() => { box.textContent = 'The numbers could not be loaded. Try again later.'; });
})();
