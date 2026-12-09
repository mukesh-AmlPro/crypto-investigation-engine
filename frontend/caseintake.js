'use strict';
// Case intake on the Cases page (Phase B A18): paste an address, hash or narrative, pick the references to link and
// open a case. The narrative is stored as an unverified analyst note; nothing in it becomes a finding.

let intakeCandidates = [];

function intakePanel() {
  return `<details class="card mt" id="ciPanel"><summary><b>Start a case from pasted text</b> ` +
    `<span class="hint">address, transaction hash or a short narrative</span></summary>` +
    `<label style="display:grid;gap:6px" class="mt">Text<textarea class="field" id="ciText" rows="5" maxlength="20000" ` +
    `style="width:100%;box-sizing:border-box" spellcheck="false"></textarea></label>` +
    `<div class="formrow mt"><button class="btn secondary" type="button" id="ciPreview">Find references</button></div>` +
    `<div id="ciCandidates" class="mt"></div>` +
    `<div class="formrow mt"><input class="field" id="ciTitle" placeholder="Case title" minlength="3" maxlength="180" style="flex:1;min-width:0">` +
    `<select class="field" id="ciPriority" aria-label="Priority"><option value="low">Low</option><option value="medium" selected>Medium</option>` +
    `<option value="high">High</option><option value="critical">Critical</option></select>` +
    `<button class="btn" type="button" id="ciCreate">Create case</button></div>` +
    `<div id="ciMessage" class="mt" role="status" aria-live="polite"></div>` +
    `<p class="hint">References are recognised by format only. The text is kept as an unverified note; claims in it are not findings.</p></details>`;
}

function intakeCandidatesHtml(out) {
  if (!out.candidates.length) return '<p class="hint">No address or transaction hash formats were found.</p>';
  return out.candidates.map((c, i) =>
    `<div class="formrow"><label class="hint"><input type="checkbox" data-ci="${i}" checked> ` +
    `${escapeHtml(c.kind === 'wallet' ? 'Wallet' : 'Transaction')} <span class="mono">${escapeHtml(c.reference)}</span></label>` +
    `<select class="field" data-ci-net="${i}" aria-label="Network for ${escapeHtml(c.reference)}">` +
    c.networks.map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join('') + `</select></div>`).join('') +
    (out.truncated ? '<p class="hint">Only the first 50 references are listed.</p>' : '') +
    `<p class="hint">${escapeHtml(out.note)}</p>`;
}

async function previewIntake() {
  const text = $('ciText').value;
  if (!text.trim()) { $('ciMessage').innerHTML = '<div class="message error">Paste some text first.</div>'; return; }
  try {
    const out = await api('/api/v1/case-intake/preview', {method: 'POST', body: JSON.stringify({text})});
    intakeCandidates = out.candidates;
    $('ciCandidates').innerHTML = intakeCandidatesHtml(out);
    $('ciMessage').innerHTML = '';
  } catch (err) {
    $('ciMessage').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  }
}

function intakeSelections(root) {
  return intakeCandidates.map((c, i) => {
    const box = root.querySelector(`[data-ci="${i}"]`);
    const net = root.querySelector(`[data-ci-net="${i}"]`);
    return box && box.checked ? {kind: c.kind, network: net ? net.value : c.networks[0], reference: c.reference} : null;
  }).filter(Boolean);
}

async function createIntakeCase() {
  const payload = {title: $('ciTitle').value.trim(), text: $('ciText').value, priority: $('ciPriority').value,
    selections: intakeSelections($('ciCandidates'))};
  if (payload.title.length < 3) { $('ciMessage').innerHTML = '<div class="message error">Give the case a title (3+ characters).</div>'; return; }
  try {
    const out = await api('/api/v1/case-intake/case', {method: 'POST', body: JSON.stringify(payload)});
    $('ciMessage').innerHTML = `<div class="message success">Created ${escapeHtml(out.case.id)} with ${escapeHtml(out.links.length)} linked reference(s).</div>`;
    if (typeof refreshCases === 'function') await refreshCases();
    if (typeof openCase === 'function') await openCase(out.case.id);
  } catch (err) {
    $('ciMessage').innerHTML = `<div class="message error">${escapeHtml(err.message)}</div>`;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const cases = document.getElementById('cases');
  if (!cases || document.getElementById('ciPanel')) return;
  const head = cases.querySelector('.sectionhead');
  (head || cases).insertAdjacentHTML('afterend', intakePanel());
  $('ciPreview').addEventListener('click', previewIntake);
  $('ciCreate').addEventListener('click', createIntakeCase);
});
