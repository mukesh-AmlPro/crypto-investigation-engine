(function () {
  'use strict';
  // CSS `scroll-behavior` does not reach scrollIntoView({behavior: 'smooth'}), so pages ask here instead (WCAG 2.3.3).
  // People who set "reduce motion" in their system get an instant jump; without matchMedia the jump is instant as well.
  function reduced() {
    try { return typeof matchMedia !== 'function' || matchMedia('(prefers-reduced-motion: reduce)').matches; }
    catch (_) { return true; }
  }
  function scrollBehavior() { return reduced() ? 'auto' : 'smooth'; }
  window.amlproReducedMotion = reduced;
  window.amlproScrollBehavior = scrollBehavior;
})();
