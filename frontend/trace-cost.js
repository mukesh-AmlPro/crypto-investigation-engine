// AMLPro S9.5.01: the most a trace can use, from the limits in the server, and what earlier traces with the same settings used.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const n = v => e(Number(v).toLocaleString('en-US'));
  const many = (v, one) => `${n(v)} ${one}${v === 1 ? '' : 's'}`;
  globalThis.traceCostHtml = function (d) {
    const m = d.most, p = d.past;
    const row = (name, k) => [name, n(m[k]), ...(p[k] ? [n(p[k].lowest), n(p[k].middle), n(p[k].highest)] : ['—', '—', '—'])];
    const left = d.searches_left_this_month;
    return `<p>This trace uses <b>${n(m.wallet_searches)} wallet search${m.wallet_searches === 1 ? '' : 'es'}</b>${left == null ? '' : ` (${n(left)} left this month)`} and at most <b>${many(m.provider_requests, 'provider request')}</b>. ` +
      (p.runs ? `${p.scope === 'organisation' ? 'Your organisation' : 'You'} finished ${many(p.runs, 'trace')} with these settings.` : 'No finished trace with these settings is recorded yet, so there is no earlier use to show.') + '</p>' +
      `<details><summary>Limits and earlier use</summary><div class="tablewrap">${table(['', 'Most possible', 'Earlier: lowest', 'Earlier: middle', 'Earlier: highest'], [row('Provider requests', 'provider_requests'), row('History pages', 'history_pages'), row('Wallets opened', 'wallets_opened')])}</div>` +
      `<p class="hint">Reading stops after ${n(m.reading_seconds)} seconds. ${e(d.note)}</p></details>`;
  };
  document.addEventListener('DOMContentLoaded', () => {
    const form = $('traceForm');
    if (!form) return;
    form.insertAdjacentHTML('afterend', '<div class="hint mt" id="trCost" aria-live="polite"></div>');
    let ticket = 0, timer = null;
    const load = async () => {
      const mine = ++ticket;
      if (!signedInUser || !$('trNetwork').value || !form.offsetParent) return;
      const filtered = ['trAsset', 'trMin', 'trFrom', 'trTo'].some(id => $(id).value.trim());
      const q = new URLSearchParams({network: $('trNetwork').value, direction: $('trDir').value, max_hops: $('trHops').value, max_addresses: $('trMax').value, filtered, target: Boolean($('trTarget').value.trim())});
      let html;
      try { html = globalThis.traceCostHtml(await api('/api/v1/intel/trace-cost?' + q)); }
      catch (err) { html = `The limits could not be loaded. ${e(err.message)}`; }
      if (mine === ticket) $('trCost').innerHTML = html;
    };
    const soon = () => { clearTimeout(timer); timer = setTimeout(load, 300); };
    form.addEventListener('change', soon);
    form.addEventListener('submit', () => { ticket++; });
    if ($('trTemplate')) $('trTemplate').addEventListener('change', soon);  // a template sets the fields without a change event
    window.addEventListener('hashchange', soon);
    new MutationObserver(() => { if (!$('trGo').disabled) soon(); }).observe($('trGo'), {attributes: true, attributeFilter: ['disabled']});  // a trace ended
    const wait = setInterval(() => { if (signedInUser && $('trNetwork').value) { clearInterval(wait); soon(); } }, 500);
  });
})();
