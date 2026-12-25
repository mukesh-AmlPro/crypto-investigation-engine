// AMLPro S12.20: runs before the first picture. Without it a signed-in person saw the sign-in page for a moment on every visit, and the light theme started dark.
// The cookie is only a hint for what to paint first; who is signed in is decided by the server (readSession in app.js), and showAuth takes the hint away.
'use strict';
(function () {
  if (/(?:^|;\s*)amlpro_csrf=./.test(document.cookie)) document.documentElement.classList.add('opening');
  let saved = null; try { saved = localStorage.getItem('amlpro_theme'); } catch { /* theme.js handles it */ }
  if (saved === 'light' || (saved !== 'dark' && typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: light)').matches)) document.body.classList.add('light');
})();
