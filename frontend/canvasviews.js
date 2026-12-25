// AMLPro S3.19: several named views of one canvas: position, filters, folded branches and layout, kept with the saved canvas.
'use strict';
(function () {
  const MAX = 12, e = s => escapeHtml(s), num = v => Number.isFinite(v), box = {views: []};

  /** Views that can be used, from a saved canvas or an imported file. Anything unknown is dropped. */
  globalThis.canvasViewsClean = list => (Array.isArray(list) ? list : []).filter(v => v && typeof v.name === 'string' && v.name.trim() && v.positions && typeof v.positions === 'object').slice(0, MAX).map(v => ({
    name: v.name.trim().slice(0, 60), saved_at: String(v.saved_at || '').slice(0, 30), view: v.view, filters: v.filters && typeof v.filters === 'object' ? v.filters : {},
    collapsed: (Array.isArray(v.collapsed) ? v.collapsed : []).filter(x => typeof x === 'string').slice(0, 2000),
    positions: Object.fromEntries(Object.entries(v.positions).filter(([, p]) => Array.isArray(p) && num(p[0]) && num(p[1])).slice(0, 5000).map(([id, p]) => [id, [p[0], p[1]]]))}));

  globalThis.canvasViewTake = (name, exported, now) => ({name, saved_at: now, view: exported.view, filters: exported.filters || {}, collapsed: exported.collapsed || [],
    positions: Object.fromEntries(exported.nodes.map(n => [n.id, [Math.round(n.x * 10) / 10, Math.round(n.y * 10) / 10]]))});

  /** Puts nodes where the view had them. Returns how many addresses came to the canvas after the view was saved. */
  globalThis.canvasViewPlace = (view, nodes) => {
    let later = 0;
    nodes.forEach((n, id) => { const p = Object.hasOwn(view.positions, id) ? view.positions[id] : null; if (p) [n.x, n.y] = p; else later++; });
    return later;
  };

  document.addEventListener('DOMContentLoaded', () => {
    const anchor = $('fcFiltersBtn');
    if (!anchor || typeof fcExportObject !== 'function') return;
    anchor.insertAdjacentHTML('afterend', '<select class="field" id="cvPick" aria-label="Views of this canvas" title="Views of this canvas"></select>');
    const draw = () => { $('cvPick').innerHTML = `<option value="">Views (${box.views.length})</option>${box.views.map((v, i) => `<option value="${i}">${e(v.name)}</option>`).join('')}<option value="add">+ Keep the present view…</option>${box.views.length ? '<option value="drop">Remove a view…</option>' : ''}`; };
    const plain = fcExportObject, load = fcLoadObject;
    fcExportObject = () => ({...plain(), views: box.views});
    fcLoadObject = (g, imported) => { load(g, imported); box.views = globalThis.canvasViewsClean(g.views); box.of = FC.seed; draw(); };
    // A canvas that was started from another address has other places: its views begin empty.
    const own = () => { if (box.of !== FC.seed) { box.views = []; box.of = FC.seed; } };
    draw();
    $('cvPick').addEventListener('focus', () => { own(); draw(); });
    $('cvPick').addEventListener('change', ev => {
      own();
      const choice = ev.target.value;
      ev.target.value = '';
      if (!FC.seed || !choice) { if (choice) notify('Start a canvas first', 'error'); draw(); return; }
      if (choice === 'add') {
        const name = (prompt('Name of this view', `View ${box.views.length + 1}`) || '').trim().slice(0, 60);
        if (name) {
          const at = box.views.findIndex(v => v.name === name), view = globalThis.canvasViewTake(name, plain(), new Date().toISOString());
          if (at < 0 && box.views.length >= MAX) notify(`A canvas keeps at most ${MAX} views. Remove one first.`, 'error');
          else { if (at < 0) box.views.push(view); else box.views[at] = view; notify(`View "${name}" kept${at < 0 ? '' : ' again'}. Save the canvas to store it.`, 'success'); }
        }
      } else if (choice === 'drop') {
        const name = (prompt('Name of the view to remove', box.views[box.views.length - 1].name) || '').trim(), left = box.views.filter(v => v.name !== name);
        if (name) notify(left.length < box.views.length ? `View "${name}" removed. Save the canvas to store this.` : 'No view has that name', left.length < box.views.length ? 'success' : 'error');
        box.views = left;
      } else {
        const v = box.views[Number(choice)];
        if (v) {
          const later = globalThis.canvasViewPlace(v, FC.nodes);
          FC.collapsed = new Set(v.collapsed.filter(id => FC.nodes.has(id)));
          FC.hl = null;
          const active = fcApplyFilters(v.filters);
          fcRender();
          if (!fcApplySavedView(v.view)) fcFit();
          notify(`View "${v.name}"${active.length ? ', filters on: ' + active.join(', ') : ''}${later ? `. ${later} address${later === 1 ? ' was' : 'es were'} added after it was kept and ${later === 1 ? 'stays' : 'stay'} where ${later === 1 ? 'it is' : 'they are'}` : ''}.`);
        }
      }
      draw();
    });
  });
})();
