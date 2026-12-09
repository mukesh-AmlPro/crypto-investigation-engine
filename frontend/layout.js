// AMLPro workspace layout: compact top bar, canvas-first fund-flow page (full-height canvas, one toolbar row,
// filters and export in their own menus). Layout and structure are AMLPro's own; MetaSleuth-style tools were
// used only as inspiration for a canvas-first workflow.
'use strict';
(function () {
  const CSS = `
.top{margin-bottom:18px}.top .eyebrow,.top .h1+.muted{display:none}.top .h1{font-size:22px;margin:0;letter-spacing:-.4px;white-space:nowrap}
body.route-flow .main{padding:14px 18px 10px}body.route-flow .top{margin:-14px -18px 10px;padding-left:18px;padding-right:18px}
body.route-flow [data-page="flow"]>.card{padding:10px;border-radius:14px}
body.route-flow #fcWrap{height:calc(100vh - 185px);min-height:460px}body.route-flow #fcPanel{max-height:calc(100vh - 185px);min-height:460px}
body.route-flow.fc-filters-open #fcWrap,body.route-flow.fc-filters-open #fcPanel{height:calc(100vh - 290px);max-height:calc(100vh - 290px)}
.fc-toolbar{display:block;margin-bottom:10px}.fc-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.fc-row #fcNet{width:150px}.fc-row #fcAddr{flex:1;min-width:200px;max-width:440px}.fc-row #fcFind{width:180px}.fc-grow{flex:1}
.fc-group{display:inline-flex;border:1px solid var(--line);border-radius:10px;overflow:hidden}.fc-group .btn{border:0;border-radius:0;border-right:1px solid var(--line)}.fc-group .btn:last-child{border-right:0}
.fc-filters{margin-top:8px;padding:8px;border:1px solid var(--line);border-radius:10px;background:#0c182a}body.light .fc-filters{background:#f7f9fc}
.fc-menu{position:relative}.fc-menu summary{list-style:none;cursor:pointer;display:inline-block}.fc-menu summary::-webkit-details-marker{display:none}
.fc-menu-list{position:absolute;right:0;top:calc(100% + 6px);z-index:30;min-width:200px;display:flex;flex-direction:column;gap:2px;padding:6px;background:var(--panel);border:1px solid var(--line);border-radius:12px;box-shadow:0 16px 40px #0008}
.fc-menu-list .btn{width:100%;text-align:left;background:transparent;border:0}.fc-menu-list .btn:hover{background:var(--panel2)}.fc-menu-list hr{border:0;border-top:1px solid var(--line);margin:4px 0;width:100%}
[data-page="overview"]>.card:first-child{text-align:center;padding:42px 28px;background:radial-gradient(ellipse at 50% 0,#68451c66,transparent 70%),var(--panel)}
[data-page="overview"]>.card:first-child .sectionhead{justify-content:center}[data-page="overview"]>.card:first-child h2{font-size:28px;letter-spacing:-.6px}
[data-page="overview"] #quickForm{max-width:820px;margin:18px auto 0;background:var(--bg);border:1px solid var(--line);border-radius:14px;padding:8px}
[data-page="overview"] #quickForm .field{border:0;background:transparent;font-size:16px}
[data-page="overview"] .overview-workflow-head{margin:26px 2px 12px}
.overview-workflows{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.overview-action{display:flex;min-width:0;min-height:170px;flex-direction:column;gap:8px;padding:18px;border:1px solid var(--line);border-radius:14px;background:linear-gradient(145deg,#251a0e,var(--panel));text-decoration:none;color:var(--text);transition:transform .16s,border-color .16s,box-shadow .16s}
.overview-action:hover,.overview-action:focus-visible{transform:translateY(-2px);border-color:#b78a4a;box-shadow:0 12px 30px #0005;color:var(--text);outline:none}
.overview-kicker{font-size:10px;letter-spacing:1.4px;color:var(--accent);font-weight:700}
.overview-action strong{font-size:17px;letter-spacing:-.2px}
.overview-action>span:not(.overview-kicker){font-size:12px;line-height:1.6;color:var(--muted);max-width:52ch}
.overview-action b{display:flex;justify-content:space-between;gap:12px;margin-top:auto;font-size:11px;color:var(--accent)}
body.light [data-page="overview"]>.card:first-child{background:radial-gradient(ellipse at 50% 0,#f4e3c3,transparent 70%),#fff}
body.light .overview-action{background:linear-gradient(145deg,#fff,#faf6ef);color:var(--text)}
@media(max-width:700px){.overview-workflows{grid-template-columns:minmax(0,1fr)}.overview-action{min-height:145px}}`;
  // On the canvas the sidebar shrinks to icons for more room, without changing the saved preference.
  let autoCollapsed = false;
  function route() {
    const name = (location.hash || '#overview').slice(1).split('?')[0] || 'overview', flow = name === 'flow';
    document.body.classList.toggle('route-flow', flow);
    const shell = window.AMLProShell, collapsed = document.body.classList.contains('side-collapsed');
    if (!shell) return;
    if (flow && !collapsed) { shell.setSidebarCollapsed(true); autoCollapsed = true; }
    else if (!flow && autoCollapsed) { shell.setSidebarCollapsed(false); autoCollapsed = false; }
  }
  document.addEventListener('DOMContentLoaded', () => {
    const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    const qh = document.querySelector('[data-page="overview"]>.card:first-child h2');
    if (qh) qh.textContent = 'Start an investigation';
    const fb = document.getElementById('fcFiltersBtn'), row = document.getElementById('fcFilterRow');
    fb?.addEventListener('click', () => {
      const open = row.classList.toggle('hidden') === false;
      fb.setAttribute('aria-expanded', String(open)); document.body.classList.toggle('fc-filters-open', open);
      window.dispatchEvent(new Event('resize'));
    });
    // Close the export menu after an action, or when clicking elsewhere.
    document.addEventListener('click', e => {
      document.querySelectorAll('details.fc-menu[open]').forEach(d => {
        if (!d.contains(e.target) || e.target.closest('.fc-menu-list .btn')) d.removeAttribute('open');
      });
    });
    document.getElementById('sideToggle')?.addEventListener('click', () => { autoCollapsed = false; });
    route();
  });
  window.addEventListener('hashchange', route);
})();
