// AMLPro S6.18.02: a case's own alert deadline and escalation person, and the alerts in the case with their deadlines.
'use strict';
(function () {
  const e = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const base = id => '/api/v1/cases/' + encodeURIComponent(String(id));
  const when = t => e(String(t || '').slice(0, 16).replace('T', ' ')) + ' UTC';
  const SEVERITIES = ['low', 'medium', 'high', 'critical'];

  function ruleText(d) {
    if (d.closed) return '<p>This case is closed, so its alerts do not escalate.</p>';
    const r = d.rule, defaults = Object.entries(d.defaults || {}).map(([k, v]) => `${e(k)} ${Number(v)} h`).join(', ');
    if (!r) return `<p>No rule of its own. Default deadlines apply: ${defaults}.</p>`;
    const person = r.person_email ? `Then tell <b>${e(r.person_email)}</b>` + (r.person_can_open ? '.' : '. <b>This person can no longer open the case and will not be told. Choose someone else.</b>') : 'No escalation person chosen.';
    return `<p>Acknowledge alerts of ${e(r.min_severity)} severity${r.min_severity === 'critical' ? '' : ' or higher'} within <b>${Number(r.ack_hours)} h</b>. ${person} <span class="hint">Set by ${e(r.updated_by)}, ${when(r.updated_at)}.</span></p>`;
  }
  function alertsHtml(d) {
    if (!d.alerts.length) return '<p class="hint">No alerts in this case.</p>';
    return '<ul style="margin:4px 0;padding-left:18px;overflow-wrap:anywhere">' + d.alerts.map(a => {
      const x = a.escalation || {};
      return `<li style="margin:4px 0">${e(a.title)} <span class="hint">${e(a.severity)} · ${e(a.status)} · raised ${when(a.created_at)}` +
        (x.due_at ? ` · ${x.overdue ? 'overdue since' : 'due'} ${when(x.due_at)}` : '') + (x.escalated_at ? ` · escalated ${when(x.escalated_at)}: ${e(x.reason)}` : '') + '</span>' +
        (d.can_acknowledge && a.status === 'open' ? ` <button class="btn secondary" type="button" data-ack-alert="${e(a.id)}">Acknowledge</button>` : '') + '</li>';
    }).join('') + '</ul>' + (d.more_alerts ? `<p class="hint">Only the first ${d.alerts.length} alerts are shown.</p>` : '');
  }
  function formHtml(d) {
    if (!d.can_edit) return '';
    const r = d.rule || {ack_hours: 4, min_severity: 'high', person_email: ''}, option = (v, text, on) => `<option value="${e(v)}"${on ? ' selected' : ''}>${e(text)}</option>`;
    return '<form class="formrow" data-role="alert-rule-form">' +
      `<label class="hint">Acknowledge within (hours) <input class="field" name="hours" type="number" min="0.25" max="168" step="0.25" required value="${Number(r.ack_hours)}" style="width:100px"></label>` +
      `<label class="hint">Alerts from severity <select class="field" name="severity">${SEVERITIES.map(s => option(s, s, s === r.min_severity)).join('')}</select></label>` +
      `<label class="hint">Escalate to <select class="field" name="person">${option('', 'Nobody extra', !r.person_email)}${d.people.map(p => option(p, p, p === r.person_email)).join('')}</select></label>` +
      `<button class="btn secondary" type="submit">Save alert rule</button>${d.rule ? '<button class="btn secondary" type="button" data-rule-remove>Use the default deadlines</button>' : ''}</form>`;
  }
  const html = d => '<h3 style="margin:0 0 4px">Alert deadlines and escalation</h3>' + ruleText(d) + formHtml(d) + alertsHtml(d) +
    `<p class="hint">${e(d.note)}</p><div class="message hidden" data-role="alert-rule-msg" role="status"></div>`;

  async function load(id, panel) {
    let box = panel.querySelector('[data-role="alert-rule"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'alert-rule'; box.style.marginTop = '12px'; panel.append(box); }
    box.dataset.caseId = id;
    const draw = d => {
      if (box.dataset.caseId !== id) return;        // another case was opened meanwhile
      box.innerHTML = html(d);
      const send = async (path, options) => {
        try { draw(await api(base(id) + path, options)); }
        catch (err) { const m = box.querySelector('[data-role="alert-rule-msg"]'); m.className = 'message error'; m.textContent = err.message; }
      };
      const form = box.querySelector('[data-role="alert-rule-form"]');
      if (form) form.onsubmit = ev => { ev.preventDefault(); const f = form.elements;
        send('/alert-rule', {method: 'PUT', body: JSON.stringify({ack_hours: Number(f.hours.value), min_severity: f.severity.value, person_email: f.person.value})}); };
      box.onclick = ev => {
        const ack = ev.target.closest('[data-ack-alert]');
        if (ack) send(`/alerts/${encodeURIComponent(ack.dataset.ackAlert)}/acknowledge`, {method: 'POST'});
        else if (ev.target.closest('[data-rule-remove]')) send('/alert-rule', {method: 'DELETE'});
      };
    };
    try { draw(await api(base(id) + '/alert-rule')); }
    catch (err) { box.innerHTML = `<div class="message error">Alert deadlines could not be loaded. ${e(err.message)}</div>`; }
  }
  globalThis.caseAlertRuleUi = {load, html};
})();
