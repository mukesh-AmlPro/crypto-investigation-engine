// AMLPro theme switch (S12.18.02). Until the user picks a theme with the toggle, the workspace follows the operating system's light/dark setting and
// changes with it; where the light preference cannot be read, the black-and-gold enterprise theme (enterprise.css) stays. A manual choice is remembered in this
// browser and wins over the system. Light colours live in light.css (scoped to body.light). Graph canvases keep a dark background for contrast.
'use strict';
(function () {
  const store = {get() { try { return localStorage.getItem('amlpro_theme'); } catch { return null; } },
                 set(v) { try { localStorage.setItem('amlpro_theme', v); } catch {} }};
  function apply(light) {
    document.body.classList.toggle('light', light);
    const b = document.getElementById('themeToggle');
    if (b) {
      b.setAttribute('aria-pressed', String(light));
      b.textContent = light ? '☾' : '☀';
      b.title = light ? 'Switch to dark theme' : 'Switch to light theme';
    }
  }
  document.addEventListener('DOMContentLoaded', () => {
    const top = document.querySelector('header.top .topright');
    if (top) top.insertAdjacentHTML('afterbegin', '<button class="btn secondary" type="button" id="themeToggle" style="padding:8px 11px" aria-label="Toggle light theme">☀</button>');
    const saved = store.get();
    let automatic = saved !== 'light' && saved !== 'dark';
    if (automatic && typeof matchMedia === 'function') {
      // Query light explicitly so unsupported preferences retain enterprise dark.
      const system = matchMedia('(prefers-color-scheme: light)');
      const sync = () => { if (automatic) apply(system.matches); };
      sync();
      if (system.addEventListener) system.addEventListener('change', sync);
      else system.addListener?.(sync);
    } else {
      apply(saved === 'light');
    }
    document.getElementById('themeToggle')?.addEventListener('click', () => {
      automatic = false;
      const light = !document.body.classList.contains('light'); store.set(light ? 'light' : 'dark'); apply(light);
    });
  });
})();
