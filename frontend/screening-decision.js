// AMLPro S7.21.08/.09: record a decision on a saved screening, and approve or decline decisions named to you.
// The server checks ownership, the four-eyes rule and writes the audit record; the browser only sends the choice
// and shows the server's answer.
'use strict';
(function () {
  const e = v => escapeHtml(String(v ?? ''));
  const KINDS = ['address', 'transaction', 'deposit', 'withdrawal'];
  const DECISIONS = [['hold', 'Hold for more information'], ['escalate', 'Escalate'], ['reject', 'Reject'],
    ['accept_risk', 'Accept risk and proceed under our procedure']];
  const STATES = {recorded: 'Recorded (no second approval)', awaiting_approval: 'Awaiting approval',
    approved: 'Approved', approval_declined: 'Approval declined', expired: 'Ended. Decide again'};
  const ID = /^[0-9a-f-]{36}$/;

  function stateLabel(state) {
    return STATES[state] || 'Unknown state';
  }

  function payload(subject, decision, rationale, approver, until) {
    if (!subject || !KINDS.includes(subject.kind) || !ID.test(String(subject.screening_id || ''))) return null;
    if (!DECISIONS.some(([v]) => v === decision)) return null;
    const text = String(rationale || '').trim();
    if (!text) return null;
    const body = {kind: subject.kind, screening_id: subject.screening_id, decision, rationale: text};
    const email = String(approver || '').trim();
    if (email) body.approver_email = email;
    if (decision === 'accept_risk' && until) body.valid_until = until;
    return body;
  }

  function historyHtml(items) {
    if (!Array.isArray(items) || !items.length) return '<p class="hint">No decision recorded on this screening yet.</p>';
    return '<ul class="list">' + items.map(d => `<li><strong>${e(d.decision_label)}</strong> · ${e(stateLabel(d.state))}` +
      ` · ${e(d.analyst)} · ${e(d.recorded_at)}${d.approver ? ` · approver ${e(d.approver)}` : ''}${d.valid_until ? ` · accepted until ${e(d.valid_until)}` : ''}` +
      `<br><span class="hint">${e(d.rationale)}</span>` +
      (d.approval ? `<br><span class="hint">${e(d.approval.by)}: ${e(d.approval.comment)}</span>` : '') + '</li>').join('') +
      '</ul>';
  }

  function awaitingHtml(items) {
    if (!Array.isArray(items) || !items.length) return '<p class="hint">No decisions are waiting for your approval.</p>';
    return items.map(d => `<div class="card mt" data-sdec-item="${e(d.id)}"><p><strong>${e(d.decision_label)}</strong>` +
      ` by ${e(d.analyst)} on a ${e(d.kind)} screening (${e(d.network)}) · result: ${e(d.screening_result)}</p>` +
      `<p class="hint">${e(d.rationale)}</p><p class="hint">Screening SHA-256 ${e(d.screening_sha256)}</p>` +
      `<div class="formrow"><input class="field" data-sdec-comment="${e(d.id)}" maxlength="2000" ` +
      'placeholder="Your comment (required)" aria-label="Approval comment">' +
      `<button class="btn sm" type="button" data-sdec-approve="${e(d.id)}">Approve</button>` +
      `<button class="btn secondary sm" type="button" data-sdec-decline="${e(d.id)}">Decline</button></div></div>`).join('');
  }

  async function loadHistory(box, subject) {
    try {
      const d = await api(`/api/v1/intel/screen/decisions?kind=${subject.kind}&screening_id=${subject.screening_id}`);
      box.innerHTML = historyHtml(d && d.items);
    } catch (err) {
      box.innerHTML = `<div class="message error">${e(err.message)}</div>`;
    }
  }

  function mount(host, subject) {
    if (!host || !subject || !KINDS.includes(subject.kind) || !ID.test(String(subject.screening_id || ''))) return;
    const box = typeof document !== 'undefined' && document.createElement ? document.createElement('div') : null;
    const html = '<div class="formrow"><span class="hint">Decision on this saved screening</span>' +
      '<select class="field" data-sdec-decision aria-label="Decision">' +
      DECISIONS.map(([v, l]) => `<option value="${v}">${e(l)}</option>`).join('') + '</select>' +
      '<input class="field" data-sdec-rationale maxlength="2000" placeholder="Reason (required)" aria-label="Reason">' +
      '<input class="field" data-sdec-approver type="email" maxlength="254" placeholder="Approver email (second person)" ' +
      'aria-label="Approver email">' +
      '<label class="hint">Accepted until (last day, UTC; only for accepting a risk) <input class="field" data-sdec-until type="date"></label>' +
      '<button class="btn secondary sm" type="button" data-sdec-save>Record decision</button></div>' +
      '<p class="hint">Accepting risk on a finding or an incomplete check needs a second person in your organisation. ' +
      'A decision does not change the screening result, and AMLPro does not credit, block or release funds.</p>' +
      '<div class="message hidden" data-sdec-msg role="status"></div><div data-sdec-history></div>';
    let root = host;
    if (box) { box.innerHTML = html; host.appendChild(box); root = box; } else { host.innerHTML += html; }
    const msg = root.querySelector('[data-sdec-msg]'), button = root.querySelector('[data-sdec-save]');
    const history = root.querySelector('[data-sdec-history]');
    const say = (text, kind) => { msg.textContent = text; msg.className = `message ${kind}`; };
    loadHistory(history, subject);
    button.addEventListener('click', async () => {
      if (button.disabled) return;
      const body = payload(subject, root.querySelector('[data-sdec-decision]').value,
        root.querySelector('[data-sdec-rationale]').value, root.querySelector('[data-sdec-approver]').value, (root.querySelector('[data-sdec-until]') || {}).value);
      if (body && body.decision === 'accept_risk' && !body.valid_until) { say('Name the last day on which the risk is accepted.', 'error'); return; }
      if (!body) { say('Give a reason for the decision.', 'error'); return; }
      button.disabled = true;
      try {
        const d = await api('/api/v1/intel/screen/decisions', {method: 'POST', body: JSON.stringify(body)});
        say(`${d.decision_label}: ${stateLabel(d.state)}. Recorded in the audit trail.`, 'success');
        await loadHistory(history, subject);
      } catch (err) {
        say(err.message, 'error');
      } finally {
        button.disabled = false;
      }
    });
  }

  async function refreshAwaiting(host) {
    if (!host) return;
    try {
      const d = await api('/api/v1/intel/screen/decisions?awaiting=me');
      host.innerHTML = awaitingHtml(d && d.items);
    } catch (err) {
      host.innerHTML = `<div class="message error">${e(err.message)}</div>`;
      return;
    }
    for (const outcome of ['approve', 'decline']) {
      for (const b of host.querySelectorAll(`[data-sdec-${outcome}]`)) {
        b.addEventListener('click', async () => {
          const id = b.getAttribute(`data-sdec-${outcome}`);
          const comment = (host.querySelector(`[data-sdec-comment="${id}"]`) || {}).value || '';
          if (!ID.test(id) || !comment.trim()) { b.textContent = 'Comment required'; return; }
          b.disabled = true;
          try {
            await api(`/api/v1/intel/screen/decisions/${id}/approval`, {method: 'POST',
              body: JSON.stringify({outcome: outcome === 'approve' ? 'approved' : 'declined', comment: comment.trim()})});
            await refreshAwaiting(host);
          } catch (err) {
            b.disabled = false;
            b.textContent = err.message;
          }
        });
      }
    }
  }

  globalThis.screeningDecision = {mount, payload, historyHtml, awaitingHtml, stateLabel, refreshAwaiting};
  if (typeof document === 'undefined' || !document.addEventListener) return;
  document.addEventListener('DOMContentLoaded', () => {
    const host = document.getElementById('sdAwaiting'), refresh = document.getElementById('sdRefresh');
    if (!host) return;
    if (refresh) refresh.addEventListener('click', () => refreshAwaiting(host));
    const onPage = () => { if ((location.hash || '').slice(1) === 'screen') refreshAwaiting(host); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (typeof NETS !== 'undefined' && NETS.length) { clearInterval(wait); onPage(); } }, 500);
  });
})();
