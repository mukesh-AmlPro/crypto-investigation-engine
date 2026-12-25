// AMLPro analytics page: counts from the workspace's own records (GET /api/v1/analytics).
// Bars are plain HTML; every bar carries its number as text, so nothing depends on colour alone.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const fmt = n => Number(n || 0).toLocaleString();
  // Outcome -> status tone (state, not series identity). Labels are always printed beside the bar.
  const TONE = {'Official Sanctions Match': 'crit', 'Verified Illicit Attribution': 'crit', 'High-Risk Exposure': 'serious',
    'Suspicious / Under Review': 'warn', 'No Direct Match Found': 'neutral', 'Insufficient Data': 'muted',
    critical: 'crit', high: 'serious', medium: 'warn', low: 'neutral'};
  const ORDER = ['Official Sanctions Match', 'Verified Illicit Attribution', 'High-Risk Exposure', 'Suspicious / Under Review',
    'No Direct Match Found', 'Insufficient Data'];

  function bars(map, order, empty) {
    const keys = (order || Object.keys(map)).filter(k => map[k]);
    if (!keys.length) return `<p class="hint">${esc(empty)}</p>`;
    const max = Math.max(...keys.map(k => map[k]));
    return '<div class="an-bars">' + keys.map(k => `<div class="an-bar" title="${esc(k)}: ${fmt(map[k])}"><span class="an-label">${esc(k)}</span>` +
      `<span class="an-track"><i class="an-fill ${TONE[k] || 'seq'}" style="width:${Math.max(2, Math.round(map[k] / max * 100))}%"></i></span>` +
      `<b class="an-val">${fmt(map[k])}</b></div>`).join('') + '</div>';
  }

  function daily(series) {
    const total = series.map(d => d.wallet + d.transaction);
    const max = Math.max(1, ...total);
    if (!total.some(Boolean)) return '<p class="hint">No searches in this period.</p>';
    const step = Math.max(1, Math.ceil(series.length / 8));
    return '<div class="an-cols" role="img" aria-label="Searches per day">' + series.map((d, i) => {
      const t = total[i];
      return `<div class="an-col" tabindex="0" title="${esc(d.date)}: ${fmt(t)} search(es) (${fmt(d.wallet)} wallet, ${fmt(d.transaction)} transaction)">` +
        `<i style="height:${t ? Math.max(3, Math.round(t / max * 100)) : 0}%"></i>` +
        `<small>${i % step === 0 || i === series.length - 1 ? esc(d.date.slice(5)) : ''}</small></div>`;
    }).join('') + `</div><p class="hint">Peak ${fmt(max)} per day. Hover or focus a bar for the exact count.</p>`;
  }

  function change(now, before) {
    if (!before) return '';
    const p = Math.round((now - before) / before * 100);
    return `<small class="${p >= 0 ? 'up' : 'down'}">${p >= 0 ? '▲' : '▼'} ${Math.abs(p)}% vs previous</small>`;
  }

  function tiles(d) {
    const a = d.alerts || {};
    const list = [['Searches', d.totals.searches, change(d.totals.searches, d.previous.searches)],
      ['Addresses screened', d.totals.screened, change(d.totals.screened, d.previous.screened)],
      ['Flagged results', d.totals.flagged, ''],
      ['Alerts raised', d.totals.alerts, change(d.totals.alerts, d.previous.alerts)],
      ['Open alerts now', a.open_now, ''],
      ['Median time to resolve', a.median_hours_to_resolve == null ? '—' : a.median_hours_to_resolve + ' h', '']];
    return list.map(([k, v, c]) => `<div class="an-tile"><span>${esc(k)}</span><b>${typeof v === 'number' ? fmt(v) : esc(v)}</b>${c}</div>`).join('');
  }

  function render(d) {
    el('anScope').textContent = (d.scope === 'team' ? 'Whole team (Super Admin view)' : 'Your own activity') + ` · ${d.from} to ${d.to}`;
    el('anTiles').innerHTML = tiles(d);
    el('anSummary').innerHTML = '<b>Summary</b><ul>' + (d.summary || []).map(x => `<li>${esc(x)}</li>`).join('') + '</ul>';
    el('anDaily').innerHTML = daily(d.series || []);
    el('anStatus').innerHTML = bars(d.screening.by_status || {}, ORDER, 'No screening in this period.');
    el('anNetwork').innerHTML = bars(d.screening.by_network || {}, null, 'No screening in this period.');
    el('anAlerts').innerHTML = bars(d.alerts.by_severity || {}, ['critical', 'high', 'medium', 'low'], 'No alerts raised in this period.');
    el('anAlertNote').textContent = `${fmt(d.alerts.raised)} raised · ${fmt(d.alerts.open_now)} open now`;
    const c = d.cases || {};
    el('anCases').innerHTML = `<div class="an-mini"><div><span>Opened</span><b>${fmt(c.opened)}</b></div><div><span>Closed</span><b>${fmt(c.closed)}</b></div>` +
      `<div><span>Watched addresses</span><b>${fmt(Object.values(d.watchlist || {}).reduce((x, y) => x + y, 0))}</b></div></div>` +
      bars(c.by_priority || {}, ['critical', 'high', 'medium', 'low'], 'No cases opened in this period.');
    el('anNote').textContent = d.note || '';
  }

  async function load() {
    try {
      el('anSummary').innerHTML = globalThis.loadingHtml?.('the summary', 2) ?? '<p class=\"hint\">Loading…</p>';
      render(await api('/api/v1/analytics?days=' + encodeURIComponent(el('anDays').value || '30')));
    } catch (err) { el('anSummary').innerHTML = `<div class="message error">The figures could not be loaded, so they are unknown, not zero. ${esc(err.message)}</div>`; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('anDays')) return;
    el('anDays').addEventListener('change', load);
    const onPage = () => { if ((location.hash || '').slice(1) === 'analytics' && typeof signedInUser !== 'undefined' && signedInUser) load(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.analyticsUx = {bars, daily, tiles, render};
}());
