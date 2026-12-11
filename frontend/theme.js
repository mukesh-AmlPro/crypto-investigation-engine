// AMLPro theme switch. Calm light theme is the default (light.css); dark is one click away and the choice is remembered
// in this browser. Graph canvases keep a dark background so lines and risk colours keep their contrast.
'use strict';
(function () {
  // Colours live in light.css (scoped to body.light). Light is the default; a saved choice wins.

  const store = {get() { try { return localStorage.getItem('amlpro_theme'); } catch { return null; } },
                 set(v) { try { localStorage.setItem('amlpro_theme', v); } catch {} }};
  function apply(light) {
    document.body.classList.toggle('light', light);
    const b = document.getElementById('themeToggle');
    if (b) { b.textContent = light ? '☾' : '☀'; b.title = light ? 'Switch to dark theme' : 'Switch to light theme'; }
  }
  document.addEventListener('DOMContentLoaded', () => {
    const top = document.querySelector('header.top .topright');
    if (top) top.insertAdjacentHTML('afterbegin', '<button class="btn secondary" type="button" id="themeToggle" style="padding:8px 11px" aria-label="Toggle light theme">☀</button>');
    apply(store.get() !== 'dark');
    document.getElementById('themeToggle')?.addEventListener('click', () => {
      const light = !document.body.classList.contains('light'); store.set(light ? 'light' : 'dark'); apply(light);
    });
  });
})();
