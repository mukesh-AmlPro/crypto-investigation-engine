// AMLPro S6.17.02: open alerts about the same outside address or transaction, shown together above the alert list.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

  globalThis.alertCampaignsHtml = function (d) {
    const groups = d.items || [];
    if (!groups.length && !d.partial) return '';
    return '<details><summary>Repeated alerts: ' + plural(d.group_count, 'group') + ' in the last ' + e(d.days) + ' days</summary>' +
      groups.map((g, i) => '<div class="message" style="overflow-wrap:anywhere"><b>' + plural(g.alert_count, 'alert') + ' · ' + plural(g.wallet_count, 'watched wallet') + ' · ' + e(g.highest_severity) + '</b>' +
        '<div>' + (g.kind === 'address' ? 'Same outside address: ' + addrLink(g.network, g.value, g.value) : 'Same transaction: ' + txLink(g.network, g.value)) + ' (' + e(netName(g.network)) + ')</div>' +
        '<div class="hint">' + g.alert_types.map(x => e(x.replaceAll('_', ' '))).join(', ') + ' · ' + e(fmtTime(g.first_at)) + ' to ' + e(fmtTime(g.last_at)) + '</div>' +
        '<div class="formrow"><button class="btn secondary" type="button" data-focus-group-alert="' + e(g.first_to_review) + '">Open the first to review</button>' +
        (g.alerts.length ? '<button class="btn secondary" type="button" data-campaign-ack="' + i + '">Acknowledge ' + g.alerts.length + (g.open_count > g.alerts.length ? ' of ' + g.open_count : '') + ' open</button>' : '') +
        '</div></div>').join('') +
      '<p class="hint">' + (d.partial ? 'Only the newest ' + e(d.alerts_read) + ' alerts were compared. ' : '') +
      (d.group_count > groups.length ? 'Only the first ' + groups.length + ' groups are shown. ' : '') +
      (d.services_left_out ? 'Addresses labelled as a service and left out: ' + e(d.services_left_out) + '. ' : '') + e(d.note) + '</p></details>';
  };

  let current = null;
  globalThis.loadAlertCampaigns = async function () {
    let box = $('alCampaigns');
    if (!box) {
      $('alTable').insertAdjacentHTML('beforebegin', '<div id="alCampaigns"></div>');
      box = $('alCampaigns');
      if (!box) return;
      box.addEventListener('click', async ev => {
        const open = ev.target.closest('[data-focus-group-alert]'), ack = ev.target.closest('[data-campaign-ack]');
        if (open) { globalThis.openAlert(open.dataset.focusGroupAlert); return; }
        const group = ack && current && current.items[Number(ack.dataset.campaignAck)];
        if (!group || !window.confirm('Acknowledge ' + plural(group.alerts.length, 'alert') + ' about the same ' + group.kind + '? They stay on record.')) return;
        ack.disabled = true;
        try {
          const r = await api('/api/v1/monitoring/alerts/bulk', {method: 'POST', body: JSON.stringify({alerts: group.alerts, changes: {status: 'acknowledged'}})});
          notify('Acknowledged ' + plural(r.batch_size, 'alert') + '.', 'success');
        } catch (err) { notify(err.message, 'error'); }
        globalThis.openAlert(null);
      });
    }
    const wasOpen = !!box.querySelector('details[open]');
    try {
      current = await api('/api/v1/monitoring/alert-campaigns');
      box.innerHTML = globalThis.alertCampaignsHtml(current);
      if (wasOpen && box.querySelector('details')) box.querySelector('details').open = true;
    } catch (err) { current = null; box.innerHTML = '<p class="hint">Repeated alerts could not be grouped: ' + e(err.message) + '</p>'; }
  };
})();
