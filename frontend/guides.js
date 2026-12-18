// AMLPro public typology guides (S13.1). Markdown is escaped first; only **bold** and paragraphs are rendered.
'use strict';
(function () {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const md = t => esc(t).split(/\n{2,}/).map(p => '<p>' + p.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>') + '</p>').join('');
  const list = document.getElementById('guideList'), body = document.getElementById('guideBody');
  async function show(slug) {
    const g = await fetch('/api/v1/public/guides/' + encodeURIComponent(slug), {credentials: 'omit'}).then(r => r.json());
    body.hidden = false;
    body.innerHTML = `<h2>${esc(g.title)}</h2><p class="muted">Version ${esc(g.version)} · updated ${esc(g.updated)}</p>` + md(g.body);
  }
  fetch('/api/v1/public/guides', {credentials: 'omit'}).then(r => r.json()).then(d => {
    list.innerHTML = '<ul>' + d.items.map(g => `<li><a href="#${esc(g.slug)}" data-guide="${esc(g.slug)}">${esc(g.title)}</a> <span class="muted">v${esc(g.version)}</span></li>`).join('') + '</ul>' +
      `<p class="muted">${esc(d.note)}</p>`;
    list.querySelectorAll('[data-guide]').forEach(a => a.addEventListener('click', () => show(a.dataset.guide)));
    if (location.hash.length > 1) show(location.hash.slice(1)).catch(() => {});
  }).catch(() => { list.textContent = 'Guides could not be loaded.'; });
  globalThis.guidesUi = {md};
})();
