// AMLPro: Database intelligence card (Super Admin, Data transparency page). Every figure comes from the live database.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const n = v => v === null || v === undefined ? '—' : Number(v).toLocaleString('en-IN');
  const mb = v => v === null || v === undefined ? '—' : (v / 1048576).toLocaleString('en-IN', {maximumFractionDigits: 0}) + ' MB';
  const tbl = (h, rows) => '<div class="tablewrap"><table><thead><tr>' + h.map(x => `<th>${e(x)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + r.map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</tbody></table></div>';
  const kv = o => Object.entries(o || {}).map(([k, v]) => `${e(k)} ${n(v)}`).join(', ') || '—';

  function render(d) {
    if (!d.storage) return `<p class="hint">${e(d.note || 'Counting from the database…')}</p>`;
    const s = d.storage, m = d.mbal;
    let h = `<p class="hint">Computed ${e(d.computed_at)} in ${e(d.compute_seconds)} s${d.counting ? '. <b>A new count is running</b>; these are the previous figures.' : '. Press Recount now for fresh figures.'}</p>`;
    h += '<h3 style="font-size:13px">Storage</h3>' + tbl(['Figure', 'Value'], [
      ['Database file', mb(s.database_bytes)], ['Volume used', `${mb(s.volume_used_bytes)} of ${mb(s.volume_total_bytes)} (${e(s.volume_used_pct)}%)`],
      ['Volume free', mb(s.volume_free_bytes)], ['Backups', `${mb(s.backups_bytes)} (limit ${mb(s.backup_limit_bytes)})`],
      ['Staged import file', mb(s.staged_import_bytes)], ['Free pages inside the database', n(s.free_pages)]]);
    if (s.bytes_by_table) h += '<details><summary>Size by table</summary>' + tbl(['Table or index', 'Size'], Object.entries(s.bytes_by_table).map(([k, v]) => [e(k), mb(v)])) + '</details>';
    h += `<h3 style="font-size:13px">Labels (all sources): ${n(d.address_labels_total.labels)} labels on ${n(d.address_labels_total.unique_addresses)} unique addresses</h3>` +
      tbl(['Dataset', 'Origin', 'Labels', 'Unique addresses', 'Duplicate labels', 'Networks', 'Top categories', 'Licence'],
        d.label_datasets.map(x => [e(x.dataset), e(x.origin), n(x.labels), n(x.unique_addresses), n(x.duplicate_labels), kv(x.by_network),
          kv(Object.fromEntries(Object.entries(x.by_category).slice(0, 8))), e(x.licence)]));
    if (d.sanctions.length) h += '<h3 style="font-size:13px">Official sanctions lists</h3>' + tbl(['List', 'Active addresses', 'Unique addresses', 'Licence'],
      d.sanctions.map(x => [e(x.list), n(x.active_addresses), n(x.unique_addresses), e(x.licence)]));
    if (d.research_observations && d.research_observations.bitcoinheist_observed_addresses !== undefined)
      h += `<p>BitcoinHeist research observations: <b>${n(d.research_observations.bitcoinheist_observed_addresses)}</b> addresses (context only, not labels).</p>`;
    if (m) {
      const i = m.import;
      h += `<h3 style="font-size:13px">MBAL research dataset</h3><p>Import: <b>${e(i.status)}</b> · ${n(i.rows_done)} of ${n(i.expected_rows)} rows (${e(i.progress_pct)}%)` +
        (i.verification_passed ? ' · verification passed' : '') + (i.finalized ? ' · backup verified, zip deleted' : '') + (i.error ? ` · error: ${e(i.error)}` : '') + '</p>' +
        tbl(['Figure', 'Count'], [['Stored records', n(m.stored_records)], ['Unique valid addresses', n(m.unique_addresses)],
          ['Duplicate records skipped', n(m.duplicate_records_skipped)], ['Quarantined records', n(m.quarantined_records)]]) +
        (Object.keys(m.quarantine_reasons).length ? '<p class="hint">Quarantine reasons: ' + kv(m.quarantine_reasons) + '</p>' : '') +
        tbl(['Network', 'Records', 'Unique addresses'], Object.entries(m.by_network).map(([k, v]) => [e(k), n(v.records), n(v.unique_addresses)])) +
        `<details><summary>By category (${Object.keys(m.by_category).length})</summary>` + tbl(['Category', 'Records'], Object.entries(m.by_category).map(([k, v]) => [e(k), n(v)])) + '</details>' +
        `<p class="hint">Licence: ${e(m.licence)}</p>`;
    }
    return h + `<p class="hint">${e(d.note)}</p>`;
  }

  let timer = null;
  async function load(refresh) {
    clearTimeout(timer);
    try {
      const d = await api('/api/v1/admin/database-intelligence' + (refresh ? '?refresh=true' : ''));
      el('dbiBody').innerHTML = render(d);
      // Look again while a count runs, only while this page is open.
      if (d.counting) timer = setTimeout(() => { if ((location.hash || '').slice(1) === 'data') load(false); }, 10000);
    }
    catch (err) { el('dbiBody').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('dbiCard')) return;
    el('dbiRefresh').addEventListener('click', () => load(true));
    const onPage = () => {
      const admin = typeof signedInUser !== 'undefined' && signedInUser && signedInUser.role === 'super_admin';
      el('dbiCard').classList.toggle('hidden', !admin);
      if (admin && (location.hash || '').slice(1) === 'data') load(false);
    };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof signedInUser !== 'undefined' && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.dbIntelUx = {render};
})();
