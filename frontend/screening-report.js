// AMLPro S7.21.07: download one saved screening as a KYT report (PDF, CSV or JSON).
// The server builds the report from the saved record, checks the plan and writes the audit record;
// the browser only asks for the file and shows the server's answer.
'use strict';
(function () {
  const KINDS = ['address', 'transaction', 'deposit', 'withdrawal'];
  const FORMATS = ['pdf', 'csv', 'json'], ADVANCED = [...FORMATS, 'transactions', 'counterparties', 'evidence', 'graphml', 'svg', 'package'];

  function reportPath(kind, screeningId, format, product = 'quick') {
    if (!KINDS.includes(kind) || !(product === 'advanced' ? ADVANCED : FORMATS).includes(format) || !/^[0-9a-f-]{36}$/.test(String(screeningId || ''))) return null;
    return `/api/v1/intel/screen/report/${kind}/${screeningId}?format=${format}${product === 'advanced' ? '&product=advanced' : ''}`;
  }

  function mount(host, subject) {
    if (!host || !subject || !reportPath(subject.kind, subject.screening_id, 'json')) return;
    const box = typeof document !== 'undefined' && document.createElement ? document.createElement('div') : null;
    const html = '<div class="formrow"><span class="hint">KYT report of this saved screening (result, factor explanations with evidence references, analyst reviews, ' +
      'limits and a SHA-256 to check it)</span>' +
      '<button class="btn secondary sm" type="button" data-skyt="pdf">Download report (PDF)</button>' +
      '<button class="btn secondary sm" type="button" data-skyt="csv">Download report (CSV)</button>' +
      '<button class="btn secondary sm" type="button" data-skyt="json">Download report (JSON)</button></div>' +
      '<div class="message hidden" data-skyt-msg role="status"></div>';
    let root = host;
    if (box) { box.innerHTML = html; host.appendChild(box); root = box; } else { host.innerHTML += html; }
    globalThis.screeningDecision?.mount(host, subject);
    const msg = root.querySelector('[data-skyt-msg]');
    const say = (text, kind) => { msg.textContent = text; msg.className = `message ${kind}`; };
    for (const format of FORMATS) {
      const button = root.querySelector(`[data-skyt="${format}"]`);
      button.addEventListener('click', async () => {
        if (button.disabled) return;
        button.disabled = true;
        try {
          await downloadGet(reportPath(subject.kind, subject.screening_id, format),
            `amlpro-kyt-${subject.kind}-${String(subject.screening_id).slice(0, 8)}.${format}`);
          say('Report downloaded. It is a lead to review, not proof; the download is recorded in the audit trail.', 'success');
        } catch (err) {
          say(err.message, 'error');
        } finally {
          button.disabled = false;
        }
      });
    }
  }

  globalThis.screeningReport = {mount, reportPath};
})();
