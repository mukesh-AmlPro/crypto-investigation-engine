// AMLPro S12.21.09: a long table gets a search field, a choice for columns with few values, and is shown in portions. It works on the rows that are
// already in the page, so links, buttons and the scripts that write the table stay as they are. The line beside it always says how many rows there are.
'use strict';
(function () {
  // container: rows shown at once, columns that become a choice
  const LISTS = {ncTable: [12, ['Live status', 'Family', 'Implementation']], dsTable: [15, ['Category', 'Network', 'Status']], lbTable: [15, ['Network', 'Category', 'Classification', 'Status']], dsHealth: [12, []], snVersions: [8, []], snChanges: [10, ['Change']], invTable: [15, ['Network']], dbiBody: [12, []], relrOut: [20, ['Area', 'Status', 'Next']]};
  const MAX_VALUES = 40;
  const wordsFit = (text, query) => { const t = text.toLowerCase(); return query.toLowerCase().split(/\s+/).filter(Boolean).every(w => t.includes(w)); };
  // rows: [{text, cells}], filter: {text, picks: {column: value}} -> the numbers of the rows that fit
  const matching = (rows, f) => rows.map((r, i) => i).filter(i => wordsFit(rows[i].text, f.text || '') && Object.entries(f.picks || {}).every(([c, v]) => !v || rows[i].cells[c] === v));
  const statusText = (shown, fit, all) => fit < all ? `${shown} of ${fit} matching rows, ${all} in all` : `${shown} of ${all} rows`;
  globalThis.longLists = {LISTS, matching, statusText};
  if (typeof MutationObserver === 'undefined' || !document.addEventListener) return;

  function enhance(table, size, wanted, state) {
    const body = table.tBodies[0];
    if (!body || table.dataset.ll || body.rows.length <= size) return;
    table.dataset.ll = '1';
    const heads = [...(table.tHead?.rows[0]?.cells || [])].map(h => h.textContent.trim()), rows = [...body.rows].map(tr => ({tr, text: tr.textContent, cells: Object.fromEntries([...tr.cells].map((c, i) => [heads[i], c.textContent.trim()]))}));
    const bar = document.createElement('div'), foot = document.createElement('div'), box = table.closest('.tablewrap') || table, find = document.createElement('input'), said = document.createElement('span'), more = document.createElement('button');
    bar.className = 'formrow ll-bar'; bar.setAttribute('role', 'search'); foot.className = 'formrow ll-foot';
    find.className = 'field'; find.type = 'search'; find.placeholder = 'Filter this list'; find.setAttribute('aria-label', `Filter this list of ${rows.length} rows`); find.value = state.text || '';
    said.className = 'hint'; said.setAttribute('role', 'status'); more.type = 'button'; more.className = 'btn secondary sm';
    bar.append(find); foot.append(said, more);
    for (const name of wanted) {
      const values = [...new Set(rows.map(r => r.cells[name]).filter(Boolean))].sort();
      if (values.length < 2 || values.length > MAX_VALUES) continue;
      const s = document.createElement('select'); s.className = 'field'; s.dataset.col = name; s.setAttribute('aria-label', name);
      for (const v of ['', ...values]) { const o = document.createElement('option'); o.value = v; o.textContent = v || `${name}: all`; s.append(o); }
      if (values.includes((state.picks || {})[name])) s.value = state.picks[name];
      bar.append(s);
    }
    let limit = size;
    const draw = () => {
      state.text = find.value; state.picks = Object.fromEntries([...bar.querySelectorAll('select')].map(s => [s.dataset.col, s.value]));
      const fit = matching(rows, state), on = new Set(fit.slice(0, limit)), left = fit.length - on.size;
      rows.forEach((r, i) => r.tr.classList.toggle('ll-off', !on.has(i)));
      said.textContent = fit.length ? statusText(on.size, fit.length, rows.length) : `No row fits this filter. The list has ${rows.length} rows.`;
      more.classList.toggle('hidden', !left); more.textContent = `Show ${Math.min(left, size * 2)} more`;
    };
    bar.addEventListener('input', () => { limit = size; draw(); });
    more.addEventListener('click', () => { const next = rows.filter(r => !r.tr.classList.contains('ll-off')).length; limit += size * 2; draw(); const row = rows.map(r => r.tr).filter(tr => !tr.classList.contains('ll-off'))[next]; if (row) { row.tabIndex = -1; row.focus({preventScroll: true}); } });
    box.before(bar); box.after(foot); draw();
  }
  document.addEventListener('DOMContentLoaded', () => {
    for (const [id, [size, wanted]] of Object.entries(LISTS)) {
      const root = document.getElementById(id); if (!root) continue;
      const states = [];
      const go = () => {
        // A table that was written again leaves the old field behind; what was typed is kept.
        for (const old of [...document.querySelectorAll(`[data-ll-of="${id}"]`)]) if (!old.llTable?.isConnected) old.remove();
        (root.tagName === 'TBODY' ? [root.closest('table')] : [...root.querySelectorAll('table')]).forEach((t, i) => {
          if (t.dataset.ll) return;
          enhance(t, size, wanted, states[i] = states[i] || {});
          const box = t.closest('.tablewrap') || t;
          for (const el of [box.previousElementSibling, box.nextElementSibling]) if (el?.matches('.ll-bar,.ll-foot') && !el.llTable) { el.llTable = t; el.dataset.llOf = id; }
        });
      };
      new MutationObserver(go).observe(root, {childList: true, subtree: true}); go();
    }
  });
})();
