// AMLPro: alert channels (Slack, Discord, Telegram, signed webhook) on the Watchlist page.
// The target is sent once and never returned; the list shows only a short hint.
'use strict';
(function () {
  const HELP = {
    slack: 'Slack: Apps → Incoming Webhooks → Add to a channel, then paste the https://hooks.slack.com/services/… link.',
    discord: 'Discord: Channel settings → Integrations → Webhooks → New webhook → Copy webhook URL.',
    teams: 'Microsoft Teams: in the channel open Workflows, choose a template that posts when a webhook request is received, and paste the link it gives. Old connector links (webhook.office.com) no longer work.',
    telegram: 'Telegram: create a bot with @BotFather, paste its token, add the bot to your group or channel, and enter the chat ID (or @channelname).',
    webhook: 'Webhook: an https URL on a public host. Each alert is POSTed as JSON and signed (X-AMLPro-Signature). The signing secret is shown once.'
  };
  const PLACEHOLDER = {slack: 'https://hooks.slack.com/services/…', discord: 'https://discord.com/api/webhooks/…',
    teams: 'https://….api.powerplatform.com/…/workflows/…', telegram: 'Bot token (123456:ABC…)', webhook: 'https://your-server.example/amlpro'};
  const SEV = {low: 'Low+', medium: 'Medium+', high: 'High+', critical: 'Critical'};
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(s) : String(s ?? ''));
  let armedDelete = null;

  function syncKind() {
    const kind = el('acKind').value;
    el('acHelp').textContent = HELP[kind];
    el('acTarget').placeholder = PLACEHOLDER[kind];
    el('acChat').classList.toggle('hidden', kind !== 'telegram');
  }

  function statusHtml(c) {
    if (!c.last_status) return '<span class="hint">Not used yet</span>';
    return c.last_status === 'ok' ? '<span class="good">Delivered</span>' : `<span class="bad">${e(c.last_status)}</span>`;
  }

  function render(channels) {
    if (!channels.length) { el('acList').innerHTML = '<p class="hint">No channels yet. In-app alerts are always on.</p>'; return; }
    el('acList').innerHTML = '<div class="tablewrap"><table><thead><tr><th>Name</th><th>Type</th><th>Target</th><th>Severity</th><th>Last delivery</th><th></th></tr></thead><tbody>' +
      channels.map(c => `<tr class="${c.enabled ? '' : 'muted'}"><td>${e(c.label)}${c.brief ? ' <span class="hint">brief</span>' : ''}</td><td>${e(c.kind)}</td><td class="mono">${e(c.hint)}</td>` +
        `<td>${e(SEV[c.min_severity] || c.min_severity)}</td><td>${statusHtml(c)}</td><td class="formrow">` +
        `<button class="btn secondary sm" type="button" data-ac="test" data-id="${e(c.id)}">Send test</button>` +
        `<button class="btn secondary sm" type="button" data-ac="toggle" data-on="${c.enabled ? 1 : 0}" data-id="${e(c.id)}">${c.enabled ? 'Pause' : 'Resume'}</button>` +
        `<button class="btn secondary sm" type="button" data-ac="brief" data-on="${c.brief ? 1 : 0}" data-id="${e(c.id)}" title="A brief message holds the severity and a link, no address and no transaction">${c.brief ? 'Send full messages' : 'Send brief messages'}</button>` +
        `<button class="btn secondary sm" type="button" data-ac="delete" data-id="${e(c.id)}">${armedDelete === c.id ? 'Confirm delete' : 'Delete'}</button></td></tr>`).join('') +
      '</tbody></table></div>';
  }

  async function load() {
    if (!el('acList')) return;
    try { render((await api('/api/v1/monitoring/channels')).channels || []); }
    catch (err) { el('acList').innerHTML = `<p class="hint">${e(err.message)}</p>`; }
  }

  async function add(ev) {
    ev.preventDefault();
    const kind = el('acKind').value;
    const body = {kind, label: el('acLabel').value.trim(), target: el('acTarget').value.trim(), min_severity: el('acSeverity').value};
    if (kind === 'telegram') body.chat_id = el('acChat').value.trim();
    try {
      const c = await api('/api/v1/monitoring/channels', {method: 'POST', body: JSON.stringify(body)});
      el('acTarget').value = ''; el('acLabel').value = ''; el('acChat').value = '';
      const box = el('acSecret');
      if (c.signing_secret) {
        box.innerHTML = `<b>Webhook signing secret (shown once):</b> <code class="mono">${e(c.signing_secret)}</code><br><span class="hint">${e(c.signing_note || '')}</span>`;
        box.classList.remove('hidden');
      } else { box.classList.add('hidden'); box.innerHTML = ''; }
      if (typeof notify === 'function') notify('Channel added. Use “Send test” to check it.', 'success');
      load();
    } catch (err) { if (typeof notify === 'function') notify(err.message, 'error'); }
  }

  async function act(ev) {
    const b = ev.target.closest('[data-ac]');
    if (!b) return;
    const id = b.dataset.id, base = `/api/v1/monitoring/channels/${encodeURIComponent(id)}`;
    try {
      if (b.dataset.ac === 'test') {
        b.disabled = true; b.textContent = 'Sending…';
        const r = await api(base + '/test', {method: 'POST'});
        if (typeof notify === 'function') notify(r.ok ? 'Test alert delivered.' : `Test failed: ${r.status}`, r.ok ? 'success' : 'error');
      } else if (b.dataset.ac === 'toggle') {
        await api(base, {method: 'PATCH', body: JSON.stringify({enabled: b.dataset.on !== '1'})});
      } else if (b.dataset.ac === 'brief') {
        await api(base, {method: 'PATCH', body: JSON.stringify({brief: b.dataset.on !== '1'})});
      } else if (b.dataset.ac === 'delete') {
        if (armedDelete !== id) { armedDelete = id; return load(); }
        armedDelete = null;
        await api(base, {method: 'DELETE'});
      }
    } catch (err) { if (typeof notify === 'function') notify(err.message, 'error'); }
    load();
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('acForm')) return;
    el('acKind').addEventListener('change', syncKind);
    el('acForm').addEventListener('submit', add);
    el('acList').addEventListener('click', act);
    syncKind();
  });
  window.loadAlertChannels = load;
}());
