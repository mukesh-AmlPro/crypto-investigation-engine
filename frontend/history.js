// AMLPro: wallet history download page and the Super Admin limits/quotas card.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let lastPreviewKey = '';

  function request() {
    return {
      network: $('hdNetwork').value,
      addresses: $('hdAddresses').value,
      direction: $('hdDirection').value,
      date_from: $('hdFrom').value || null,
      date_to: $('hdTo').value || null,
      assets: $('hdAssets').value.split(',').map(a => a.trim()).filter(Boolean),
    };
  }

  function detailText(err) { return err && err.message ? err.message : String(err); }

  async function loadQuota() {
    try {
      const q = await api('/api/v1/intel/history/quota');
      $('hdQuota').textContent = q.unlimited
        ? `Downloads: no monthly limit (Super Admin) · max ${q.max_addresses_per_request} wallets per request`
        : `Downloads left this month: ${q.remaining} of ${q.limit} · max ${q.max_addresses_per_request} wallets per request`;
    } catch (err) { $('hdQuota').textContent = 'Quota unavailable'; }
  }

  async function loadDownloads() {
    try {
      const d = await api('/api/v1/intel/history/downloads');
      const admin = signedInUser && signedInUser.role === 'super_admin';
      const rows = d.items.slice(0, 20).map(x => [e(fmtTime(x.created_at)), ...(admin ? [e(x.user_email)] : []), e(netName(x.network)),
        e(x.address_count), e(String(x.format).toUpperCase()), `<span class="tag ${x.status === 'completed' ? 'live' : 'plan'}">${e(x.status)}</span>`,
        e(x.rows == null ? '—' : x.rows)]);
      $('hdDownloads').innerHTML = table(['Time', ...(admin ? ['User'] : []), 'Network', 'Wallets', 'Format', 'Status', 'Rows'], rows);
    } catch (err) { $('hdDownloads').innerHTML = `<div class="empty">${e(detailText(err))}</div>`; }
  }

  function renderPreview(d) {
    const m = d.meta;
    const head = `<div class="message success">Preview: ${e(m.wallets)} wallet(s) on ${e(m.network_name)} · ${e(m.rows)} transfer(s) found in the first history page of the wallets` +
      (m.duplicates_removed.length ? ` · ${e(m.duplicates_removed.length)} duplicate address(es) removed` : '') +
      `<br>${e(d.notice)}</div>`;
    const wallets = d.wallets.map(w => {
      const status = {complete: 'live', empty: '', partial: 'plan', error: 'plan'}[w.status] || '';
      const rows = w.preview_rows.map(r => [e(fmtTime(r.timestamp)), txLink(r.network, r.tx_hash), e(r.direction || '—'),
        addrLink(r.network, r.sender), addrLink(r.network, r.receiver), e(r.asset || '—'), e(r.amount ?? '—'), e(r.fee ?? '—')]);
      return `<div class="card mt"><div class="sectionhead"><div><h2 class="mono" style="font-size:13px">${e(w.address)}</h2>` +
        `<small>${e(w.transfers_retrieved)} retrieved · ${e(w.transfers_exported)} match the filters · source: ${e(w.sources.join(', '))}</small></div>` +
        `<span class="tag ${status}">${e(w.status)}</span></div>` +
        (w.limitations.length ? `<div class="hint">${w.limitations.map(e).join('<br>')}</div>` : '') +
        `<div class="tablewrap mt">${table(['Time', 'Transaction', 'Direction', 'Sender', 'Receiver', 'Asset', 'Amount', 'Fee'], rows)}</div></div>`;
    }).join('');
    $('hdResult').innerHTML = head + wallets;
  }

  async function preview(ev) {
    ev.preventDefault();
    const btn = ev.submitter; if (btn) btn.disabled = true;
    $('hdResult').innerHTML = '<div class="message">Retrieving history from the network’s data source…</div>';
    try {
      const body = request();
      const d = await api('/api/v1/intel/history/preview', {method: 'POST', body: JSON.stringify(body)});
      lastPreviewKey = JSON.stringify(body);
      renderPreview(d);
    } catch (err) {
      $('hdResult').innerHTML = `<div class="message error">${e(detailText(err))}</div>`;
    } finally { if (btn) btn.disabled = false; loadQuota(); }
  }

  async function download() {
    const body = request();
    if (!body.addresses.trim()) { notify('Enter at least one wallet address', 'error'); return; }
    if (JSON.stringify(body) !== lastPreviewKey && !confirm('You have not previewed these settings. Download anyway? A successful download uses one of your monthly downloads.')) return;
    const btn = $('hdDownload'); btn.disabled = true; btn.textContent = 'Preparing file…';
    try {
      const h = await downloadPost('/api/v1/intel/history/export', {...body, format: $('hdFormat').value}, 'amlpro-history.' + $('hdFormat').value);
      notify(`Downloaded ${h.get('X-AMLPro-Rows')} rows` + (h.get('X-AMLPro-Partial') === 'true' ? ' — some history is partial (see the summary).' : '.'), 'success');
    } catch (err) { notify(detailText(err), 'error'); }
    finally { btn.disabled = false; btn.textContent = 'Download'; loadQuota(); loadDownloads(); }
  }

  // ---------------------------------------------------------------- Super Admin limits
  async function loadSettings() {
    if (!(signedInUser && signedInUser.role === 'super_admin')) return;
    try {
      const d = await api('/api/v1/admin/settings');
      $('quotaFields').innerHTML = d.items.map(s => `<label class="formrow" style="align-items:center"><input class="field" type="number" ` +
        `data-setting="${e(s.key)}" min="${e(s.minimum)}" max="${e(s.maximum)}" value="${e(s.value)}" style="width:110px" required>` +
        `<span><strong>${e(s.description)}</strong><br><span class="hint">Default ${e(s.default)} · allowed ${e(s.minimum)}–${e(s.maximum)}` +
        (s.updated_by ? ` · last changed by ${e(s.updated_by)} ${e(fmtTime(s.updated_at))}` : '') + '</span></span></label>').join('');
    } catch (err) { msg($('quotaMessage'), detailText(err), 'error'); }
  }

  async function saveSettings(ev) {
    ev.preventDefault();
    const values = {};
    document.querySelectorAll('[data-setting]').forEach(i => { values[i.dataset.setting] = Number(i.value); });
    try {
      await api('/api/v1/admin/settings', {method: 'PUT', body: JSON.stringify({values})});
      msg($('quotaMessage'), 'Limits saved.', 'success'); loadSettings(); loadQuota();
    } catch (err) { msg($('quotaMessage'), detailText(err), 'error'); }
  }

  function onPage() {
    const page = (location.hash || '').slice(1);
    if (page === 'history') {
      if (!$('hdNetwork').options.length) fillNetworkSelect('hdNetwork', false);
      loadQuota(); loadDownloads();
    }
    if (page === 'userAdmin') loadSettings();
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('hdForm').addEventListener('submit', preview);
    $('hdDownload').addEventListener('click', download);
    $('quotaForm').addEventListener('submit', saveSettings);
    window.addEventListener('hashchange', onPage);
    // Networks load after sign-in; fill the selector and current page once they are available.
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length && signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
})();
