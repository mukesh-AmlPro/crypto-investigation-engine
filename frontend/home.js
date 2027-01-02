// Homepage: the sample investigation, one view at a time. The pictures come from product-visuals.js and use one illustrative case.
'use strict';
(function () {
  const box = document.getElementById('experienceDemo'), panel = document.getElementById('expPanel');
  if (!box || !panel || !window.amlproProductVisual) return;
  const visual = document.getElementById('expVisual') || panel;
  const review = document.getElementById('expReview');
  const tabs = [...box.querySelectorAll('[role=tab]')];
  function show(tab, focus) {
    tabs.forEach(t => { const on = t === tab; t.setAttribute('aria-selected', String(on)); t.tabIndex = on ? 0 : -1; });
    panel.setAttribute('aria-labelledby', tab.id);
    visual.innerHTML = window.amlproProductVisual(tab.dataset.view);
    if (review) review.hidden = tab.dataset.view !== 'cases';
    if (focus) { tab.focus({preventScroll: true}); tab.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'}); }
  }
  tabs.forEach((tab, i) => {
    tab.id = 'exp-' + tab.dataset.view; tab.setAttribute('aria-controls', 'expPanel');
    tab.addEventListener('click', () => show(tab));
    tab.addEventListener('keydown', e => {
      const next = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1}[e.key];
      if (next === undefined) return;
      e.preventDefault(); show(tabs[(next + tabs.length) % tabs.length], true);
    });
  });
  show(tabs[0]);
}());
