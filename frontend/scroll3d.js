// Scroll-driven 3D for the public site: each section tilts up out of depth as it enters the viewport and leans back as
// it leaves; the hero recedes as you scroll past it. CSS reads --p (entry, 0..1) and --q (exit, 0..1). Pure presentation.
'use strict';
(function () {
  if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const sections = [...document.querySelectorAll('main > section:not(.hero)')];
  const hero = document.querySelector('.hero2');
  sections.forEach(s => s.classList.add('s3d'));
  document.documentElement.classList.add('has-s3d');
  let ticking = false;
  const clamp = v => Math.max(0, Math.min(1, v));
  function update() {
    ticking = false;
    const vh = window.innerHeight;
    for (const s of sections) {
      const r = s.getBoundingClientRect();
      if (r.bottom < -200 || r.top > vh + 200) continue;
      const p = clamp((vh - r.top) / (vh * 0.55));          // 0 when the top is at the viewport bottom
      const q = clamp((-r.bottom + vh * 0.35) / (vh * 0.6)); // grows once the bottom passes the upper third
      s.style.setProperty('--p', p.toFixed(3));
      s.style.setProperty('--q', q.toFixed(3));
    }
    if (hero) hero.style.setProperty('--h', clamp(window.scrollY / vh).toFixed(3));
  }
  const onScroll = () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } };
  window.addEventListener('scroll', onScroll, {passive: true});
  window.addEventListener('resize', onScroll);
  update();
})();
