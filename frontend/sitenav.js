// Header of the public pages: phone menu and the dropdown lists.
'use strict';
(function () {
  const head = document.querySelector('.sitehead'), btn = document.getElementById('navBtn'), nav = document.getElementById('mainNav');
  if (!head || !btn || !nav) return;
  const lists = [...nav.querySelectorAll('details.mega')];
  const menu = open => { nav.classList.toggle('open', open); btn.setAttribute('aria-expanded', String(open)); btn.setAttribute('aria-label', open ? 'Close menu' : 'Open menu'); };
  btn.addEventListener('click', () => menu(!nav.classList.contains('open')));
  lists.forEach(d => d.addEventListener('toggle', () => { if (d.open) lists.forEach(o => { if (o !== d) o.open = false; }); }));
  nav.addEventListener('click', e => { if (e.target.closest('a')) { lists.forEach(d => { d.open = false; }); menu(false); } });
  document.addEventListener('click', e => { if (!head.contains(e.target)) { lists.forEach(d => { d.open = false; }); menu(false); } });
  head.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    const open = lists.find(d => d.open);
    if (open) { const last = lists.filter(d => d.open).pop(); lists.forEach(d => { d.open = false; }); last.querySelector('summary').focus(); } else if (nav.classList.contains('open')) { menu(false); btn.focus(); }
  });
}());
