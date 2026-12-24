// AMLPro workspace keyboard shortcuts (S12.18.07). "?" opens a list of shortcuts; "g" followed by a letter opens a page.
// Keys are ignored while the user types in a field, while another dialog is open, and when Ctrl, Alt or Cmd is held,
// so browser and screen-reader shortcuts keep working. "/" (global search) and Escape stay in shell.js.
'use strict';
(function () {
  const GO = [
    ['o', 'overview', 'Overview'], ['w', 'wallet', 'Wallet intelligence'], ['t', 'transaction', 'Transaction'],
    ['f', 'flow', 'Fund flow canvas'], ['a', 'graph', 'Auto trace'], ['s', 'screen', 'Screening'],
    ['m', 'watchlist', 'Watchlist and alerts'], ['c', 'cases', 'Cases'], ['i', 'assistant', 'Investigation assistant'],
    ['n', 'networks', 'Network centre'],
  ];
  const OTHER = [['/', 'Focus global search'], ['?', 'Show or hide this list'], ['Esc', 'Close this list or the transaction drawer']];
  const WAIT_MS = 1500;

  const typing = el => !!el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName || '') || el.isContentEditable === true);
  // A page is offered only when the signed-in user can see its menu link (admin pages stay hidden for others).
  const available = (doc, page) => { const a = doc.querySelector('.nav a[href="#' + page + '"]'); return !!a && !a.classList.contains('hidden'); };

  // Pure decision: what should this key press do? state.g is the time "g" was pressed, or 0.
  function decide(state, ev, ctx) {
    if (ev.ctrlKey || ev.altKey || ev.metaKey || ev.defaultPrevented) return null;
    if (ctx.helpOpen) return ev.key === 'Escape' || ev.key === '?' ? {type: 'close'} : null;
    if (!ctx.shellVisible || ctx.otherDialog || typing(ctx.active)) { state.g = 0; return null; }
    if (state.g && ctx.now - state.g <= WAIT_MS) {
      state.g = 0;
      const hit = GO.find(x => x[0] === String(ev.key).toLowerCase());
      return hit && ctx.canOpen(hit[1]) ? {type: 'go', page: hit[1]} : null;
    }
    state.g = 0;
    if (ev.key === '?') return {type: 'help'};
    if (ev.key === 'g' || ev.key === 'G') { state.g = ctx.now; return {type: 'wait'}; }
    return null;
  }

  function rows(canOpen) {
    return GO.filter(x => canOpen(x[1])).map(x => ['g then ' + x[0], 'Open ' + x[2]]).concat(OTHER);
  }

  function buildDialog(doc, list) {
    const box = doc.createElement('div');
    box.id = 'kbdHelp'; box.className = 'kbd-help hidden';
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-labelledby', 'kbdHelpTitle');
    const card = doc.createElement('div'); card.className = 'kbd-card';
    const head = doc.createElement('div'); head.className = 'sectionhead';
    const h = doc.createElement('h2'); h.id = 'kbdHelpTitle'; h.textContent = 'Keyboard shortcuts';
    const close = doc.createElement('button'); close.type = 'button'; close.className = 'btn secondary'; close.id = 'kbdHelpClose';
    close.setAttribute('aria-label', 'Close keyboard shortcuts'); close.textContent = '✕';
    head.appendChild(h); head.appendChild(close); card.appendChild(head);
    const table = doc.createElement('table'); const body = doc.createElement('tbody');
    list.forEach(([keys, what]) => {
      const tr = doc.createElement('tr'); const k = doc.createElement('td'); const d = doc.createElement('td');
      keys.split(' then ').forEach((part, i) => {
        if (i) k.appendChild(doc.createTextNode(' then '));
        const kbd = doc.createElement('kbd'); kbd.textContent = part; k.appendChild(kbd);
      });
      d.textContent = what; tr.appendChild(k); tr.appendChild(d); body.appendChild(tr);
    });
    table.appendChild(body); card.appendChild(table);
    const note = doc.createElement('p'); note.className = 'hint';
    note.textContent = 'Shortcuts do nothing while you type in a field. Ctrl, Alt and Cmd combinations are left to the browser.';
    card.appendChild(note); box.appendChild(card);
    return box;
  }

  const CSS = `.kbd-help{position:fixed;inset:0;z-index:90;background:#0009;display:grid;place-items:center;padding:16px}.kbd-help.hidden{display:none}
.kbd-card{width:min(460px,100%);max-height:90vh;overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;box-shadow:0 20px 60px #0008}
.kbd-card h2{font-size:16px;margin:0}.kbd-card table{width:100%;border-collapse:collapse;margin-top:10px}.kbd-card td{padding:6px 4px;border-top:1px solid var(--line);font-size:13px}
.kbd-card td:first-child{white-space:nowrap;color:var(--muted)}.kbd-card kbd{display:inline-block;min-width:22px;text-align:center;padding:1px 6px;border:1px solid var(--line);border-bottom-width:2px;border-radius:6px;background:var(--panel2);color:var(--text);font:12px ui-monospace,SFMono-Regular,Menlo,monospace}`;

  function install(doc, win) {
    const state = {g: 0};
    let dialog = null, returnTo = null;
    const canOpen = page => available(doc, page);
    const isOpen = () => !!dialog && !dialog.classList.contains('hidden');
    function show() {
      if (dialog) dialog.remove();
      dialog = buildDialog(doc, rows(canOpen)); doc.body.appendChild(dialog);
      dialog.addEventListener('click', ev => { if (ev.target === dialog || ev.target.closest('#kbdHelpClose')) hide(); });
      dialog.addEventListener('keydown', ev => { if (ev.key === 'Tab') { ev.preventDefault(); doc.getElementById('kbdHelpClose').focus(); } });
      returnTo = doc.activeElement; dialog.classList.remove('hidden'); doc.getElementById('kbdHelpClose').focus();
    }
    function hide() {
      if (!dialog) return; dialog.classList.add('hidden');
      if (returnTo && typeof returnTo.focus === 'function') returnTo.focus(); returnTo = null;
    }
    doc.addEventListener('keydown', ev => {
      const shell = doc.getElementById('appShell');
      const other = doc.querySelector('[role="dialog"][aria-modal="true"]:not(.hidden):not(#kbdHelp), #stepUpModal:not(.hidden)');
      const act = decide(state, ev, {helpOpen: isOpen(), shellVisible: !!shell && !shell.classList.contains('hidden'),
        otherDialog: !!other, active: doc.activeElement, now: Date.now(), canOpen});
      if (!act || act.type === 'wait') return;
      ev.preventDefault();
      if (act.type === 'help') show();
      else if (act.type === 'close') hide();
      else if (act.type === 'go') { win.location.hash = '#' + act.page; doc.getElementById('mainContent')?.focus(); }
    });
    const st = doc.createElement('style'); st.textContent = CSS; doc.head.appendChild(st);
    return {show, hide, isOpen};
  }

  globalThis.amlproShortcuts = {GO, OTHER, WAIT_MS, decide, rows, typing, buildDialog, install};
  if (typeof document !== 'undefined' && document.addEventListener && typeof window !== 'undefined') {
    document.addEventListener('DOMContentLoaded', () => install(document, window));
  }
}());
