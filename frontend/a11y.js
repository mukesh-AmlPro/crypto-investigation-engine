(function () {
  'use strict';
  // Tables and panels that scroll must be reachable without a mouse (WCAG 2.1.1). A box that really overflows and holds nothing
  // focusable gets a tab stop and a name taken from its heading; when it no longer overflows the tab stop is removed again.
  const FOCUSABLE = 'a[href],button,input,select,textarea,summary,[tabindex]:not([data-scroll-stop])';
  const nameOf = box => {
    for (let n = box; n && n.id !== 'appShell'; n = n.parentElement) {
      for (let p = n.previousElementSibling; p; p = p.previousElementSibling) {
        const h = p.matches('h2,h3,h4') ? p : p.querySelector('h2,h3,h4');
        if (h && h.textContent.trim()) return h.textContent.trim().slice(0, 80);
      }
    }
    return '';
  };
  function mark(root) {
    root.querySelectorAll('.tablewrap,.card>div,.card pre,[data-scroll-stop]').forEach(box => {
      const css = getComputedStyle(box);
      const scrolls = (box.scrollWidth > box.clientWidth + 1 && /auto|scroll/.test(css.overflowX)) || (box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(css.overflowY));
      const needed = scrolls && !box.querySelector(FOCUSABLE);
      if (needed && !box.hasAttribute('tabindex')) {
        box.tabIndex = 0; box.dataset.scrollStop = '';
        if (!box.hasAttribute('role')) { box.setAttribute('role', 'region'); box.dataset.scrollStop = 'role'; }
        if (!box.hasAttribute('aria-label')) box.setAttribute('aria-label', (nameOf(box) || 'Table') + ', scrollable');
      } else if (!needed && box.hasAttribute('data-scroll-stop')) {
        if (box.dataset.scrollStop === 'role') { box.removeAttribute('role'); box.removeAttribute('aria-label'); }
        box.removeAttribute('tabindex'); box.removeAttribute('data-scroll-stop');
      }
    });
  }
  function install() {
    const main = document.querySelector('.main');
    if (!main) return;
    let timer = null;
    const later = () => { clearTimeout(timer); timer = setTimeout(() => { const page = main.querySelector('.page.active') || main; mark(page); }, 200); };
    new MutationObserver(later).observe(main, {childList: true, subtree: true});
    window.addEventListener('resize', later); window.addEventListener('hashchange', later);
    later();
  }
  globalThis.a11yUx = {mark, nameOf};
  if (typeof document !== 'undefined' && document.addEventListener) document.addEventListener('DOMContentLoaded', install);
}());
