// S1.12.01: share a case with named teammates (viewer or editor). Access is enforced on the server.
'use strict';
(function () {
  const url = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/members';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  function rows(items, canManage) {
    if (!items.length) return '<p class="hint">Not shared. Only the owner, assignee, reviewer and the Super Admin can open this case.</p>';
    return '<ul style="margin:6px 0 0 18px">' + items.map(m => `<li>${esc(m.email)} · ${m.access === 'editor' ? 'can edit' : 'can view'}` +
      (canManage ? ` <button class="secondary" type="button" data-remove-member="${esc(m.user_id)}">Remove</button>` : '') + '</li>').join('') + '</ul>';
  }
  function ensurePanel() {
    let panel = document.getElementById('caseMembersPanel');
    const detail = document.getElementById('caseDetail');
    if (panel || !detail) return panel;
    panel = document.createElement('div');
    panel.id = 'caseMembersPanel';
    panel.style.cssText = 'margin-top:14px;border-top:1px solid var(--line);padding-top:12px';
    panel.innerHTML = '<h3 style="margin:0 0 4px">Shared with</h3><div data-role="list"></div>' +
      '<form data-role="form" class="hidden" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">' +
      '<input class="field" type="email" required placeholder="Teammate email" aria-label="Teammate email" data-role="email">' +
      '<select class="field" data-role="access" aria-label="Access"><option value="viewer">Can view</option><option value="editor">Can edit</option></select>' +
      '<button type="submit">Share</button></form><div class="message hidden" data-role="msg"></div>';
    detail.append(panel);
    return panel;
  }
  function show(panel, text, kind) {
    const m = panel.querySelector('[data-role="msg"]');
    m.textContent = text; m.className = 'message ' + (kind || 'info');
  }
  async function load(id) {
    const panel = ensurePanel();
    if (!panel || !id) return;
    try {
      const d = await api(url(id));
      panel.querySelector('[data-role="list"]').innerHTML = rows(d.items || [], d.can_manage);
      panel.querySelector('[data-role="form"]').classList.toggle('hidden', !d.can_manage);
      panel.querySelector('[data-role="msg"]').className = 'message hidden';
      loadLinks(id, panel);
      loadClients(id, panel);
      loadHyp(id, panel);
      loadTasks(id, panel);
      globalThis.caseAlertRuleUi?.load(id, panel);
      loadTime(id, panel);
      loadRedaction(id, panel);
      loadQuality(id, panel);
      loadManifest(id, panel);
      loadExports(id, panel);
      loadNarrative(id, panel);
      loadIncident(id, panel);
      loadLosses(id, panel);
      loadReceipts(id, panel);
      loadRecoveries(id, panel);
      loadExhibits(id, panel);
      loadPreservation(id, panel);
      loadAuthority(id, panel);
      loadCounsel(id, panel);
      loadIntake(id, panel);
      loadTriage(id, panel);
      loadScope(id, panel);
      loadReferralDocs(id, panel);
      loadPursuit(id, panel);
      loadEntities(id, panel);
      panel.querySelectorAll('[data-remove-member]').forEach(b => b.addEventListener('click', async () => {
        b.disabled = true;
        try { await api(url(id) + '/' + encodeURIComponent(b.dataset.removeMember), {method: 'DELETE'}); await load(id); }
        catch (e) { show(panel, e.message, 'error'); b.disabled = false; }
      }));
      const form = panel.querySelector('[data-role="form"]');
      form.onsubmit = async ev => {
        ev.preventDefault();
        try {
          await api(url(id), {method: 'POST', body: JSON.stringify({email: form.querySelector('[data-role="email"]').value.trim(),
            access: form.querySelector('[data-role="access"]').value})});
          form.reset(); await load(id); show(panel, 'Shared. The teammate sees the case on their next refresh.', 'success');
        } catch (e) { show(panel, e.message, 'error'); }
      };
    } catch (e) { show(panel, e.message, 'error'); }
  }
  // S1.12.03: expiring links that let an outside party upload files into this case.
  const linksUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/submission-links';
  function linkRows(items) {
    if (!items.length) return '<p class="hint">No submission links yet.</p>';
    return '<ul style="margin:6px 0 0 18px">' + items.map(l => `<li>${esc(l.used_files)} of ${esc(l.max_files)} files · expires ${esc(String(l.expires_at).slice(0, 16).replace('T', ' '))} UTC · ` +
      (l.active ? `active <button class="secondary" type="button" data-revoke-link="${esc(l.id)}">Revoke</button>` : (l.revoked_at ? 'revoked' : 'closed')) + '</li>').join('') + '</ul>';
  }
  async function loadLinks(id, panel) {
    let box = panel.querySelector('[data-role="links"]');
    if (!box) {
      box = document.createElement('div');
      box.dataset.role = 'links';
      box.style.marginTop = '12px';
      panel.append(box);
    }
    try {
      const d = await api(linksUrl(id));
      box.innerHTML = '<h3 style="margin:0 0 4px">Evidence submission links</h3><p class="hint">Let a victim or their adviser upload files into this case without an account. Files arrive labelled as unverified.</p>' +
        linkRows(d.items || []) + '<form data-role="link-form" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">' +
        '<select class="field" data-role="hours" aria-label="Link expires after"><option value="24">Expires in 1 day</option><option value="72" selected>3 days</option><option value="336">14 days</option></select>' +
        '<select class="field" data-role="files" aria-label="Files allowed"><option>1</option><option selected>5</option><option>20</option></select>' +
        '<input class="field" data-role="instructions" maxlength="1000" placeholder="Instructions for the person (optional)">' +
        '<button type="submit">Create link</button></form><div class="message hidden" data-role="link-msg"></div>';
      box.querySelectorAll('[data-revoke-link]').forEach(b => b.addEventListener('click', async () => {
        b.disabled = true;
        try { await api(linksUrl(id) + '/' + encodeURIComponent(b.dataset.revokeLink), {method: 'DELETE'}); await loadLinks(id, panel); } catch (e) { b.disabled = false; }
      }));
      const form = box.querySelector('[data-role="link-form"]');
      form.onsubmit = async ev => {
        ev.preventDefault();
        const m = box.querySelector('[data-role="link-msg"]');
        try {
          const r = await api(linksUrl(id), {method: 'POST', body: JSON.stringify({expires_hours: Number(form.querySelector('[data-role="hours"]').value),
            max_files: Number(form.querySelector('[data-role="files"]').value), instructions: form.querySelector('[data-role="instructions"]').value})});
          await loadLinks(id, panel);
          const m2 = box.querySelector('[data-role="link-msg"]');
          m2.className = 'message success';
          m2.textContent = r.note + ' ' + location.origin + r.path;
        } catch (e) { m.className = 'message error'; m.textContent = e.message; }
      };
    } catch (e) { box.innerHTML = ''; }
  }

  // S1.12.02: client access (limited client view) and updates written for the client.
  const clientsUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/clients';
  function clientHtml(d) {
    const clients = (d.items || []).length ? '<ul style="margin:6px 0 0 18px">' + d.items.map(c => `<li>${esc(c.email)}` +
      (d.can_manage ? ` <button class="secondary" type="button" data-remove-client="${esc(c.user_id)}">Remove</button>` : '') + '</li>').join('') + '</ul>'
      : '<p class="hint">No client has access. A client sees only the title, status, dates and the updates below.</p>';
    const updates = (d.updates || []).map(u => `<li><span class="hint">${esc(String(u.created_at).slice(0, 16).replace('T', ' '))} · ${esc(u.created_by)}</span><br>${esc(u.body)}</li>`).join('');
    return '<h3 style="margin:0 0 4px">Client access</h3>' + clients +
      (d.can_manage ? '<form data-role="client-form" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><input class="field" type="email" required placeholder="Client account email" aria-label="Client account email" data-role="client-email"><button type="submit">Give client access</button></form>' : '') +
      '<h3 style="margin:12px 0 4px">Updates for the client</h3>' + (updates ? '<ul style="margin:6px 0 0 18px">' + updates + '</ul>' : '<p class="hint">No client updates yet.</p>') +
      '<form data-role="update-form" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><input class="field" required minlength="3" maxlength="5000" placeholder="Write an update the client will see" aria-label="Client update" data-role="update-body"><button type="submit">Post update</button></form>' +
      '<div class="message hidden" data-role="client-msg"></div>';
  }
  async function loadClients(id, panel) {
    let box = panel.querySelector('[data-role="clients"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'clients'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = clientHtml(await api(clientsUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="client-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      box.querySelectorAll('[data-remove-client]').forEach(b => b.addEventListener('click', async () => {
        try { await api(clientsUrl(id) + '/' + encodeURIComponent(b.dataset.removeClient), {method: 'DELETE'}); await loadClients(id, panel); } catch (e) { fail(e); }
      }));
      const cf = box.querySelector('[data-role="client-form"]');
      if (cf) cf.onsubmit = async ev => { ev.preventDefault();
        try { await api(clientsUrl(id), {method: 'POST', body: JSON.stringify({email: cf.querySelector('[data-role="client-email"]').value.trim()})}); await loadClients(id, panel); } catch (e) { fail(e); } };
      const uf = box.querySelector('[data-role="update-form"]');
      uf.onsubmit = async ev => { ev.preventDefault();
        try { await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/client-updates', {method: 'POST', body: JSON.stringify({body: uf.querySelector('[data-role="update-body"]').value})}); await loadClients(id, panel); } catch (e) { fail(e); } };
    } catch (e) { box.innerHTML = ''; }
  }
  // Cases shared with the signed-in user as a client: limited view at the top of the Cases page.
  async function loadMyClientCases() {
    const host = document.getElementById('casesCard');
    if (!host || typeof api !== 'function') return;
    try {
      const user = signedInUser;
      const d = await api('/api/v1/client/cases');
      if (user !== signedInUser || !(d.items || []).length) return;
      let card = document.getElementById('clientCasesCard');
      if (!card) { card = document.createElement('div'); card.id = 'clientCasesCard'; card.className = 'card'; host.prepend(card); }
      card.innerHTML = '<h2>Cases shared with you as a client</h2><ul style="margin:6px 0 0 18px">' + d.items.map(c =>
        `<li><button class="secondary" type="button" data-client-case="${esc(c.id)}">${esc(c.title)}</button> <span class="hint">${esc(c.status)} · updated ${esc(String(c.updated_at).slice(0, 10))}</span></li>`).join('') + '</ul><div data-role="client-case"></div>';
      card.querySelectorAll('[data-client-case]').forEach(b => b.addEventListener('click', async () => {
        const v = await api('/api/v1/client/cases/' + encodeURIComponent(b.dataset.clientCase));
        card.querySelector('[data-role="client-case"]').innerHTML = `<h3>${esc(v.title)}</h3><p class="hint">${esc(v.note)}</p>` +
          (v.progress ? `<p>Status: <b>${esc(v.status)}</b> · ${esc(v.progress.tasks_done)} task(s) done, ${esc(v.progress.tasks_open)} open</p>` : '') +
          ((v.updates || []).length ? '<ul style="margin:6px 0 0 18px">' + v.updates.map(u => `<li><span class="hint">${esc(String(u.created_at).slice(0, 16).replace('T', ' '))}</span><br>${esc(u.body)}</li>`).join('') + '</ul>' : '<p class="hint">No updates yet.</p>');
      }));
    } catch (e) { /* not signed in yet, or no client cases */ }
  }

  // S13.3: hypothesis board. Facts, alternatives and open questions are shown as separate lists.
  const hypUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/hypotheses';
  function hypHtml(items) {
    const list = (t, xs, f) => xs.length ? `<div class="hint">${t}</div><ul style="margin:2px 0 6px 18px">${xs.map(x => `<li>${esc(f(x))}</li>`).join('')}</ul>` : '';
    return '<h3 style="margin:0 0 4px">Hypotheses</h3>' + (items.length ? items.map(h => `<div style="border-top:1px solid var(--line);padding:6px 0">` +
      `<b>${esc(h.statement)}</b> <span class="hint">· ${esc(h.status)} (v${esc(h.version)})${h.status_reason ? ' · ' + esc(h.status_reason) : ''}</span>` +
      list('Supporting facts', h.supporting, f => f.kind + ' ' + f.id) + list('Contradicting facts', h.contradicting, f => f.kind + ' ' + f.id) +
      list('Plausible alternatives', h.alternatives, x => x) + list('Open questions', h.open_questions, x => x) + '</div>').join('')
      : '<p class="hint">No hypotheses yet.</p>') +
      '<form data-role="hyp-form" style="display:grid;gap:6px;margin-top:8px"><input class="field" required minlength="5" maxlength="1000" placeholder="Hypothesis to test" aria-label="Hypothesis" data-role="hyp-statement">' +
      '<input class="field" maxlength="500" placeholder="A plausible alternative explanation (optional)" aria-label="Alternative explanation" data-role="hyp-alt">' +
      '<input class="field" maxlength="500" placeholder="An open question (optional)" aria-label="Open question" data-role="hyp-q"><button type="submit">Add hypothesis</button></form>' +
      '<div class="message hidden" data-role="hyp-msg"></div>';
  }
  async function loadHyp(id, panel) {
    let box = panel.querySelector('[data-role="hyp"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'hyp'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = hypHtml((await api(hypUrl(id))).items || []);
      const f = box.querySelector('[data-role="hyp-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        const v = r => f.querySelector(`[data-role="${r}"]`).value.trim();
        try {
          await api(hypUrl(id), {method: 'POST', body: JSON.stringify({statement: v('hyp-statement'),
            alternatives: v('hyp-alt') ? [v('hyp-alt')] : [], open_questions: v('hyp-q') ? [v('hyp-q')] : []})});
          await loadHyp(id, panel);
        } catch (e) { const m = box.querySelector('[data-role="hyp-msg"]'); m.className = 'message error'; m.textContent = e.message; }
      };
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.17.03/.07: case tasks and legal deadlines.
  const taskUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/tasks';
  function taskHtml(items) {
    return '<h3 style="margin:0 0 4px">Tasks and deadlines</h3>' + (items.length ? '<ul style="margin:4px 0 0 18px">' + items.map(t =>
      `<li>${t.kind === 'legal_deadline' ? '<b>Legal deadline:</b> ' : ''}${esc(t.title)} <span class="hint">· ${esc(t.status)}${t.due_date ? ' · due ' + esc(t.due_date) : ''}` +
      `${t.assignee_email ? ' · ' + esc(t.assignee_email) : ''}</span>${t.overdue ? ' <b style="color:#c0392b">overdue</b>' : ''}` +
      (t.status === 'open' ? ` <button class="secondary" type="button" data-task-done="${esc(t.id)}">Mark done</button>` : '') + '</li>').join('') + '</ul>'
      : '<p class="hint">No tasks yet.</p>') +
      '<form data-role="task-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px"><input class="field" required minlength="3" maxlength="300" placeholder="Task" aria-label="Task" data-role="task-title">' +
      '<select class="field" data-role="task-kind" aria-label="Kind"><option value="task">Task</option><option value="legal_deadline">Legal deadline</option></select>' +
      '<input class="field" type="date" data-role="task-due" aria-label="Due date"><input class="field" type="email" placeholder="Assignee email (optional)" aria-label="Assignee email" data-role="task-who">' +
      '<button type="submit">Add task</button></form><div class="message hidden" data-role="task-msg"></div>';
  }
  async function loadTasks(id, panel) {
    let box = panel.querySelector('[data-role="tasks"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'tasks'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = taskHtml((await api(taskUrl(id))).items || []);
      const fail = e => { const m = box.querySelector('[data-role="task-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      box.querySelectorAll('[data-task-done]').forEach(b => b.addEventListener('click', async () => {
        try { await api(taskUrl(id) + '/' + encodeURIComponent(b.dataset.taskDone), {method: 'PATCH', body: JSON.stringify({status: 'done'})}); loadTasks(id, panel); } catch (e) { fail(e); }
      }));
      const f = box.querySelector('[data-role="task-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        const v = r => f.querySelector(`[data-role="${r}"]`).value.trim();
        try { await api(taskUrl(id), {method: 'POST', body: JSON.stringify({title: v('task-title'), kind: v('task-kind'), due_date: v('task-due'), assignee_email: v('task-who')})}); loadTasks(id, panel); }
        catch (e) { fail(e); }
      };
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.17.04/.08: time records and billing records (records only, no payments).
  const timeUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id));
  function timeHtml(d) {
    const h = m => (m / 60).toFixed(2) + ' h';
    return '<h3 style="margin:0 0 4px">Time and billing records</h3>' +
      `<p class="hint">Total ${h(d.total_minutes || 0)} · billable not yet invoiced ${h(d.billable_uninvoiced_minutes || 0)}. ${esc(d.note || '')}</p>` +
      ((d.items || []).length ? '<ul style="margin:2px 0 0 18px">' + d.items.slice(0, 20).map(t => `<li>${esc(t.work_date)} · ${esc(t.user_email)} · ${h(t.minutes)}` +
        `${t.billable ? '' : ' (not billable)'} · ${esc(t.description)}</li>`).join('') + '</ul>' : '') +
      ((d.invoices || []).length ? '<ul style="margin:4px 0 0 18px">' + d.invoices.map(i => `<li>${esc(i.number)} · ${esc(i.amount)} ${esc(i.currency)} · ${esc(i.status)}` +
        (i.status === 'draft' ? ` <button class="secondary" type="button" data-inv="${esc(i.id)}" data-inv-status="issued">Mark issued</button>` : '') +
        (i.status !== 'void' ? ` <button class="secondary" type="button" data-inv="${esc(i.id)}" data-inv-status="void">Void</button>` : '') + '</li>').join('') + '</ul>' : '') +
      '<form data-role="time-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px"><input class="field" type="date" required aria-label="Work date" data-role="t-date">' +
      '<input class="field" type="number" min="1" max="1440" required placeholder="Minutes" aria-label="Minutes" data-role="t-min" style="width:100px">' +
      '<input class="field" required minlength="3" maxlength="500" placeholder="What was done" aria-label="Description" data-role="t-desc">' +
      '<label class="hint"><input type="checkbox" checked data-role="t-bill"> Billable</label><button type="submit">Record time</button></form>' +
      '<form data-role="inv-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px"><input class="field" required inputmode="decimal" placeholder="Hourly rate" aria-label="Hourly rate" data-role="i-rate" style="width:120px">' +
      '<input class="field" required pattern="[A-Z]{3}" maxlength="3" placeholder="USD" aria-label="Currency code" data-role="i-cur" style="width:80px"><button type="submit">Create invoice record</button></form>' +
      '<div class="message hidden" data-role="time-msg"></div>';
  }
  async function loadTime(id, panel) {
    let box = panel.querySelector('[data-role="time"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'time'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = timeHtml(await api(timeUrl(id) + '/time'));
      const fail = e => { const m = box.querySelector('[data-role="time-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const v = (f, r) => f.querySelector(`[data-role="${r}"]`);
      const tf = box.querySelector('[data-role="time-form"]');
      tf.onsubmit = async ev => { ev.preventDefault();
        try { await api(timeUrl(id) + '/time', {method: 'POST', body: JSON.stringify({work_date: v(tf, 't-date').value, minutes: Number(v(tf, 't-min').value),
          description: v(tf, 't-desc').value.trim(), billable: v(tf, 't-bill').checked})}); loadTime(id, panel); } catch (e) { fail(e); } };
      const inf = box.querySelector('[data-role="inv-form"]');
      inf.onsubmit = async ev => { ev.preventDefault();
        try { await api(timeUrl(id) + '/invoices', {method: 'POST', body: JSON.stringify({hourly_rate: v(inf, 'i-rate').value.trim(), currency: v(inf, 'i-cur').value.trim().toUpperCase()})}); loadTime(id, panel); } catch (e) { fail(e); } };
      box.querySelectorAll('[data-inv]').forEach(b => b.addEventListener('click', async () => {
        try { await api(timeUrl(id) + '/invoices/' + encodeURIComponent(b.dataset.inv), {method: 'PATCH', body: JSON.stringify({status: b.dataset.invStatus})}); loadTime(id, panel); } catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.17.05: redaction preview of text evidence before sharing (original unchanged).
  const TEXT_EXT = /\.(txt|csv|json|log|md|html?|xml|tsv|eml)$/i;
  function redactionText(d) {
    const warning = d.truncated ? 'Incomplete preview. Do not share this partial redaction.\n'
      : d.shareable === false ? 'Do not share this preview.\n' : '';
    return `${warning}${d.note}\nRedacted: ${(d.redactions || []).map(r => r.count + ' ' + r.kind).join(', ') || 'nothing found'}\n\n${d.redacted_text}`;
  }

  // S1.14: the whole file redacted and saved as a new evidence file; the original keeps its hash.
  function redactedCopyText(d) {
    return `Saved ${d.original_filename} (SHA-256 ${d.sha256}).\nSource file ${d.source_file_id}, SHA-256 ${d.source_sha256}, unchanged.\n` +
      `Redacted: ${(d.redactions || []).map(r => r.count + ' ' + r.kind).join(', ')}\n${d.note}`;
  }

  async function loadRedaction(id, panel) {
    let box = panel.querySelector('[data-role="redact"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'redact'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      const files = ((await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/evidence/files')).items || [])
        .filter(f => f.available !== false && TEXT_EXT.test(f.original_filename || ''));
      box.innerHTML = '<h3 style="margin:0 0 4px">Redaction preview</h3>' + (files.length ? files.map(f =>
        `<button class="secondary" type="button" data-redact="${esc(f.id)}">${esc(f.original_filename)}</button> `).join('') +
        '<pre data-role="redact-out" style="white-space:pre-wrap;max-height:320px;overflow:auto"></pre>' +
        '<button class="secondary" type="button" data-role="redact-copy" hidden>Save the whole file, redacted, as new evidence</button>' : '<p class="hint">No text evidence files to preview.</p>');
      box.querySelectorAll('[data-redact]').forEach(b => b.addEventListener('click', async () => {
        const out = box.querySelector('[data-role="redact-out"]');
        const save = box.querySelector('[data-role="redact-copy"]');
        save.hidden = true;
        try {
          const d = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/evidence/files/' + encodeURIComponent(b.dataset.redact) + '/redaction-preview');
          out.textContent = redactionText(d);
          if ((d.redactions || []).length) { save.dataset.file = b.dataset.redact; save.hidden = false; }
        } catch (e) { out.textContent = e.message; }
      }));
      const save = box.querySelector('[data-role="redact-copy"]');
      if (save) save.addEventListener('click', async () => {
        const out = box.querySelector('[data-role="redact-out"]');
        save.disabled = true;
        try {
          const d = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/evidence/files/' + encodeURIComponent(save.dataset.file) + '/redacted-copy', {method: 'POST'});
          out.textContent = redactedCopyText(d);
          save.hidden = true;
        } catch (e) { out.textContent = e.message; } finally { save.disabled = false; }
      });
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.14: signed evidence manifest for the files the investigator chooses to disclose.
  async function loadManifest(id, panel) {
    let box = panel.querySelector('[data-role="manifest"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'manifest'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      const files = ((await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/evidence/files')).items || []).filter(f => f.available !== false);
      if (!files.length) { box.innerHTML = ''; return; }
      box.innerHTML = '<h3 style="margin:0 0 4px">Evidence manifest (selective disclosure)</h3>' + files.map(f =>
        `<label style="display:block"><input type="checkbox" data-mf="${esc(f.id)}"> ${esc(f.original_filename)}</label>`).join('') +
        '<label class="hint"><input type="checkbox" data-role="mf-hide"> Hide file names</label> <button type="button" data-role="mf-go">Download signed manifest</button>' +
        '<div class="message hidden" data-role="mf-msg"></div>';
      box.querySelector('[data-role="mf-go"]').addEventListener('click', async () => {
        const ids = [...box.querySelectorAll('[data-mf]:checked')].map(x => x.dataset.mf);
        const m = box.querySelector('[data-role="mf-msg"]');
        if (!ids.length) { m.className = 'message error'; m.textContent = 'Choose at least one file.'; return; }
        try {
          const d = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/evidence/manifest', {method: 'POST',
            body: JSON.stringify({file_ids: ids, withhold_names: box.querySelector('[data-role="mf-hide"]').checked})});
          const a = document.createElement('a');
          a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], {type: 'application/json'}));
          a.download = d.report_id + '.json'; a.click(); URL.revokeObjectURL(a.href);
          m.className = 'message success'; m.textContent = `Manifest ${d.report_id} with ${d.files.length} file(s). Recipients can check it at /verify-report.`;
          loadExports(id, panel);
        } catch (e) { m.className = 'message error'; m.textContent = e.message; }
      });
    } catch (e) { box.innerHTML = ''; }
  }

  // S1.11: who exported what from this case, and when (recorded server-side exports only).
  function exportsHtml(d) {
    const items = (d && Array.isArray(d.items)) ? d.items : [];
    const list = items.length ? items.map(x => `<li>${esc(x.what)}${x.format ? ' (' + esc(x.format) + ')' : ''}` +
      `${x.reference ? ' · ' + esc(x.reference) : ''} · ${esc(x.actor)} · ${esc(x.at)}` +
      `${x.content_sha256 ? '<br><span class="hint">SHA-256 ' + esc(String(x.content_sha256).slice(0, 16)) + '…</span>' : ''}</li>`).join('')
      : '<li>No exports recorded for this case yet.</li>';
    return '<h3 style="margin:0 0 4px">Export history</h3><ul style="margin:2px 0 0 18px">' + list + '</ul>' +
      (d && d.truncated ? `<p class="hint">Showing the latest ${esc(d.limit)} exports only.</p>` : '') +
      `<p class="hint">${esc((d && d.note) || '')}</p>`;
  }
  async function loadExports(id, panel) {
    let box = panel.querySelector('[data-role="exports"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'exports'; box.style.marginTop = '12px'; panel.append(box); }
    try { box.innerHTML = exportsHtml(await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/exports')); }
    catch (e) { box.innerHTML = ''; }
  }
  // S9.8: cited narrative draft; the analyst edits it and saves it as their own conclusion.
  async function loadNarrative(id, panel) {
    let box = panel.querySelector('[data-role="narrative"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'narrative'; box.style.marginTop = '12px'; panel.append(box); }
    box.innerHTML = '<h3 style="margin:0 0 4px">Narrative draft</h3><button class="secondary" type="button" data-role="nd-go">Draft from recorded facts</button><div data-role="nd-out"></div>';
    box.querySelector('[data-role="nd-go"]').onclick = async () => {
      const out = box.querySelector('[data-role="nd-out"]');
      try {
        const d = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/narrative-draft');
        out.innerHTML = (d.gaps || []).map(g => `<div class="message error">${esc(g)}</div>`).join('') +
          `<textarea class="field" rows="8" style="width:100%" data-role="nd-text" aria-label="Narrative draft"></textarea>` +
          `<p class="hint">${esc(d.note)}</p><ul style="margin:0 0 0 18px">${(d.citations || []).map(c => `<li>[${esc(c.tag)}] ${esc(c.kind)}${c.text ? ': ' + esc(c.text) : ''}</li>`).join('')}</ul>` +
          '<button type="button" data-role="nd-save">Save edited text as my conclusion</button><div class="message hidden" data-role="nd-msg"></div>';
        out.querySelector('[data-role="nd-text"]').value = d.draft;
        out.querySelector('[data-role="nd-save"]').onclick = async () => {
          const m = out.querySelector('[data-role="nd-msg"]');
          try {
            await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/findings', {method: 'POST', body: JSON.stringify({kind: 'conclusion', body: out.querySelector('[data-role="nd-text"]').value})});
            m.className = 'message success'; m.textContent = 'Saved as an investigator conclusion.';
          } catch (e) { m.className = 'message error'; m.textContent = e.message; }
        };
      } catch (e) { out.innerHTML = `<div class="message error">${esc(e.message)}</div>`; }
    };
  }

  // S8.15: one-step victim incident setup (links + response checklist as tasks).
  function loadIncident(id, panel) {
    let box = panel.querySelector('[data-role="incident"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'incident'; box.style.marginTop = '12px'; panel.append(box); }
    box.innerHTML = '<details><summary>Set up as a victim incident</summary><form data-role="inc-form" style="display:grid;gap:6px;margin-top:6px">' +
      '<select class="field" aria-label="What happened" data-role="inc-kind"><option value="">What happened? (adds first-hours steps)</option><option value="payment_to_scammer">Paid a scammer</option>' +
      '<option value="wallet_compromised">Recovery phrase or key stolen</option><option value="malicious_approval">Signed a malicious approval</option><option value="account_takeover">Exchange account taken over</option></select>' +
      '<input class="field" required pattern="[a-z0-9-]{2,40}" placeholder="Network, e.g. tron" aria-label="Network" data-role="inc-net">' +
      '<textarea class="field" rows="2" placeholder="Victim loss transaction hashes, one per line" aria-label="Loss transactions" data-role="inc-tx"></textarea>' +
      '<textarea class="field" rows="2" placeholder="Destination addresses, one per line" aria-label="Destination addresses" data-role="inc-dest"></textarea>' +
      '<button type="submit">Create response checklist and links</button></form><div class="message hidden" data-role="inc-msg"></div></details>';
    const f = box.querySelector('[data-role="inc-form"]');
    f.onsubmit = async ev => {
      ev.preventDefault();
      const net = f.querySelector('[data-role="inc-net"]').value.trim();
      const lines = r => f.querySelector(`[data-role="${r}"]`).value.split(/\s+/).map(x => x.trim()).filter(Boolean).map(reference => ({network: net, reference}));
      const m = box.querySelector('[data-role="inc-msg"]');
      try {
        const d = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/incident-setup', {method: 'POST',
          body: JSON.stringify({loss_transactions: lines('inc-tx'), destination_addresses: lines('inc-dest'), incident_kind: f.querySelector('[data-role="inc-kind"]').value})});
        m.className = 'message success';
        m.textContent = `Linked ${d.linked}, created ${d.tasks_created} tasks${d.rejected.length ? `, rejected ${d.rejected.length}` : ''}. Next: ${d.next_steps.join('; ')}. ${d.note}`;
        loadTasks(id, panel);
      } catch (e) { m.className = 'message error'; m.textContent = e.message; }
    };
  }

  // S8.19.05/.13: loss schedule; confirmed, estimated and unknown losses are reconciled per asset and never mixed.
  const lossUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/losses';
  const BASIS_LABEL = {confirmed: 'Confirmed by analyst', estimated: 'Estimated', unknown: 'Amount unknown'};
  function lossHtml(d) {
    const rec = d.reconciliation || {by_asset: [], issues: [], reported_value_by_currency: {}};
    const items = d.items || [];
    const cur = Object.entries(rec.reported_value_by_currency || {});
    return '<details' + (items.length ? ' open' : '') + '><summary>Loss schedule</summary>' +
      (rec.by_asset.length ? '<div class="tablewrap"><table style="margin-top:4px"><thead><tr><th>Asset</th><th>Network</th><th>Confirmed</th><th>Estimated</th><th>Unknown amounts</th></tr></thead><tbody>' +
        rec.by_asset.map(g => `<tr><td>${esc(g.asset)}</td><td>${esc(g.network || '—')}</td><td>${esc(g.confirmed)}</td><td>${esc(g.estimated)}</td><td>${esc(g.unknown_count)}</td></tr>`).join('') +
        '</tbody></table></div>' : '<p class="hint">No losses scheduled yet.</p>') +
      (cur.length ? '<p class="hint">Client-reported values (not AMLPro prices): ' + cur.map(([c, v]) => `${esc(c)} confirmed ${esc(v.confirmed)}, estimated ${esc(v.estimated)}`).join(' · ') + '</p>' : '') +
      ((rec.issues || []).length ? '<p><b>To reconcile</b></p><ul style="margin:2px 0 0 18px">' + rec.issues.map(i =>
        `<li>${esc(i.detail)}${i.tx_hash ? ' <span class="mono">' + esc(i.network) + ' ' + esc(i.tx_hash) + '</span>' : ''}</li>`).join('') + '</ul>'
        : (items.length ? '<p class="hint">No open reconciliation issues.</p>' : '')) +
      (items.length ? '<ul style="margin:4px 0 0 18px">' + items.map(e => `<li${e.withdrawn_at ? ' style="text-decoration:line-through"' : ''}>${esc(e.occurred_on)} · ` +
        `${esc(BASIS_LABEL[e.basis] || e.basis)} · ${e.amount ? esc(e.amount) + ' ' : ''}${esc(e.asset)}${e.network ? ' on ' + esc(e.network) : ''}` +
        `${e.tx_hash ? ' · <span class="mono">' + esc(e.tx_hash) + '</span>' : ''}${e.basis_note ? ' · ' + esc(e.basis_note) : ''}` +
        `${e.reported_value ? ' · reported ' + esc(e.reported_value) + ' ' + esc(e.reported_currency) : ''}` +
        (e.withdrawn_at ? ` <span class="hint">(withdrawn: ${esc(e.withdraw_reason || '')})</span>` :
          (e.tx_hash && e.network ? ` <button class="secondary" type="button" data-loss-verify="${esc(e.id)}">${e.verification ? 'Check on-chain again' : 'Check on-chain'}</button>` : '') +
          ` <button class="secondary" type="button" data-loss-withdraw="${esc(e.id)}">Withdraw</button>`) +
        lossVerificationHtml(e.verification) +
        '</li>').join('') + '</ul>' : '') +
      '<form data-role="loss-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
      '<input class="field" type="date" required aria-label="Loss date" data-role="l-date">' +
      '<select class="field" aria-label="Basis" data-role="l-basis"><option value="confirmed">Confirmed against a transaction</option><option value="estimated">Estimated</option><option value="unknown">Amount unknown</option></select>' +
      '<input class="field" required pattern="[A-Za-z0-9.]{1,15}" placeholder="Asset, e.g. USDT" aria-label="Asset" data-role="l-asset" style="width:120px">' +
      '<input class="field" inputmode="decimal" placeholder="Amount" aria-label="Amount" data-role="l-amount" style="width:120px">' +
      '<input class="field" pattern="[a-z0-9-]{2,40}" placeholder="Network, e.g. tron" aria-label="Network" data-role="l-net" style="width:140px">' +
      '<input class="field" maxlength="130" placeholder="Transaction hash" aria-label="Transaction hash" data-role="l-tx" style="flex:1;min-width:220px">' +
      '<input class="field" maxlength="500" placeholder="How estimated, or what is missing" aria-label="Basis note" data-role="l-note" style="flex:1;min-width:220px">' +
      '<input class="field" inputmode="decimal" placeholder="Reported value" aria-label="Client-reported value" data-role="l-val" style="width:130px">' +
      '<input class="field" pattern="[A-Z]{3}" maxlength="3" placeholder="USD" aria-label="Reported value currency" data-role="l-cur" style="width:80px">' +
      '<button type="submit">Add loss</button></form>' +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="loss-msg"></div></details>`;
  }
  // S8.19.04: the cited transaction read from the network and compared with the entry. The analyst's basis is not changed.
  const VERIFY_LABEL = {consistent: 'On-chain check: consistent', inconsistent: 'On-chain check: does not match', partial: 'On-chain check: partly checked',
    not_found: 'On-chain check: transaction not found', unavailable: 'On-chain check: source unavailable'};
  const CHECK_MARK = {pass: '✓', fail: '✗', unknown: '?', not_checked: '–'};
  function lossVerificationHtml(v) {
    if (!v) return '';
    return `<br><span class="hint"><b>${esc(VERIFY_LABEL[v.outcome] || v.outcome)}</b> · ${esc(v.source || 'source not named')} · read ${esc(v.retrieved_at || '')}` +
      ` by ${esc(v.created_by || '')}</span><ul style="margin:2px 0 0 18px">` +
      (v.checks || []).map(c => `<li class="hint">${esc(CHECK_MARK[c.result] || '?')} ${esc(c.detail)}</li>`).join('') + '</ul>';
  }
  function lossBody(get) {
    const body = {occurred_on: get('l-date'), basis: get('l-basis'), asset: get('l-asset')};
    for (const [key, role] of [['amount', 'l-amount'], ['network', 'l-net'], ['tx_hash', 'l-tx'], ['basis_note', 'l-note'], ['reported_value', 'l-val'], ['reported_currency', 'l-cur']]) {
      const v = get(role);
      if (v) body[key] = key === 'reported_currency' ? v.toUpperCase() : v;
    }
    return body;
  }
  async function loadLosses(id, panel) {
    let box = panel.querySelector('[data-role="losses"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'losses'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = lossHtml(await api(lossUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="loss-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="loss-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(lossUrl(id), {method: 'POST', body: JSON.stringify(lossBody(r => f.querySelector(`[data-role="${r}"]`).value.trim()))}); loadLosses(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-loss-verify]').forEach(b => b.addEventListener('click', async () => {
        b.disabled = true; b.textContent = 'Checking…';
        try { await api(lossUrl(id) + '/' + encodeURIComponent(b.dataset.lossVerify) + '/verify', {method: 'POST'}); loadLosses(id, panel); }
        catch (e) { b.disabled = false; b.textContent = 'Check on-chain'; fail(e); }
      }));
      box.querySelectorAll('[data-loss-withdraw]').forEach(b => b.addEventListener('click', async () => {
        const reason = (typeof prompt === 'function' ? prompt('Reason for withdrawing this loss entry') : '') || '';
        if (reason.trim().length < 3) return;
        try { await api(lossUrl(id) + '/' + encodeURIComponent(b.dataset.lossWithdraw) + '/retract', {method: 'POST', body: JSON.stringify({reason: reason.trim()})}); loadLosses(id, panel); }
        catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.03: candidates read from pasted receipt text. The text is not stored; nothing is added to the schedule by itself.
  const receiptUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/receipts';
  function receiptCandidatesHtml(c) {
    c = c || {};
    const li = (label, arr, fmt) => (arr || []).length ? `<li><b>${esc(label)}</b>: ${arr.map(fmt).join(' · ')}</li>` : '';
    const nets = n => (n || []).map(x => x === 'evm' ? 'EVM network' : x).join(', ');
    return '<ul style="margin:2px 0 0 18px">' +
      li('Transactions', c.transactions, t => `<span class="mono">${esc(t.tx_hash)}</span>${(t.networks || []).length ? ' (' + esc(nets(t.networks)) + ')' : ' (network not named)'}`) +
      li('Addresses', c.addresses, a => `<span class="mono">${esc(a.address)}</span> (${esc(nets(a.networks))})`) +
      li('Crypto amounts', c.amounts, a => `${esc(a.amount)} ${esc(a.asset)}${a.fee ? ' (fee)' : ''}`) +
      li('Client-reported values', c.reported_values, v => `${esc(v.amount)} ${esc(v.currency)}`) +
      li('Dates', c.dates, d => d.ambiguous ? `${esc(d.raw)} (ambiguous: ${(d.readings || []).map(esc).join(' or ')})` : esc(d.value)) +
      li('Networks named', c.networks_named, n => esc(n)) +
      (c.suggested_loss_entry ? '' : `<li class="hint">No loss entry prefill: ${(c.not_suggested_because || []).map(esc).join(', ')}</li>`) +
      '</ul>';
  }
  function receiptHtml(d, canEdit = true) {   // the server decides who may add; viewers get its refusal
    const items = d.items || [];
    return '<details' + (items.length ? ' open' : '') + '><summary>Receipt extraction</summary>' +
      (items.length ? '<ul style="margin:4px 0 0 18px">' + items.map(r => {
        const dropped = Object.entries(r.dropped || {});
        return `<li><b>${esc(r.label)}</b> · ${esc(r.char_count)} characters · SHA-256 <span class="mono">${esc(String(r.text_sha256 || '').slice(0, 16))}…</span>` +
          ` · ${esc(r.created_by)} ${esc(r.created_at)}` +
          (dropped.length ? `<br><span class="hint">Dropped, not stored: ${dropped.map(([k, n]) => esc(n) + ' ' + esc(k)).join(', ')}</span>` : '') +
          receiptCandidatesHtml(r.candidates) +
          (canEdit && r.candidates && r.candidates.suggested_loss_entry ? ` <button class="secondary" type="button" data-receipt-prefill="${esc(r.id)}">Prefill loss form</button>` : '') +
          '</li>';
      }).join('') + '</ul>' : '<p class="hint">No receipts read yet.</p>') +
      (canEdit ? '<form data-role="receipt-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
        '<input class="field" required minlength="3" maxlength="120" placeholder="Which receipt, e.g. exchange withdrawal e-mail" aria-label="Receipt name" data-role="r-label" style="flex:1;min-width:220px">' +
        '<textarea class="field" required minlength="10" maxlength="20000" rows="4" placeholder="Paste the receipt text. Remove any seed phrase or password first." aria-label="Receipt text" data-role="r-text" style="flex-basis:100%"></textarea>' +
        '<button type="submit">Read receipt</button></form>' : '') +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="receipt-msg"></div></details>`;
  }
  // Values for the loss form from a suggested entry. The basis is left to the analyst; the note names the receipt.
  function receiptPrefill(r) {
    const e = (r.candidates || {}).suggested_loss_entry;
    if (!e) return null;
    return {'l-date': e.occurred_on, 'l-asset': e.asset, 'l-amount': e.amount, 'l-net': e.network || '', 'l-tx': e.tx_hash,
      'l-val': e.reported_value || '', 'l-cur': e.reported_currency || '',
      'l-note': `From receipt "${r.label}" (SHA-256 ${String(r.text_sha256 || '').slice(0, 16)}…); check on-chain`};
  }
  async function loadReceipts(id, panel) {
    let box = panel.querySelector('[data-role="receipts"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'receipts'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      const d = await api(receiptUrl(id));
      box.innerHTML = receiptHtml(d);
      const msg = (text, cls) => { const m = box.querySelector('[data-role="receipt-msg"]'); m.className = 'message ' + cls; m.textContent = text; };
      const f = box.querySelector('[data-role="receipt-form"]');
      if (f) f.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => f.querySelector(`[data-role="${r}"]`).value;
        try { await api(receiptUrl(id), {method: 'POST', body: JSON.stringify({label: get('r-label').trim(), text: get('r-text')})}); loadReceipts(id, panel); }
        catch (e) { msg(e.message, 'error'); }
      };
      box.querySelectorAll('[data-receipt-prefill]').forEach(b => b.addEventListener('click', () => {
        const values = receiptPrefill((d.items || []).find(r => r.id === b.dataset.receiptPrefill) || {});
        const lf = panel.querySelector('[data-role="loss-form"]');
        if (!values || !lf) { msg('Open the loss schedule first.', 'error'); return; }
        for (const [role, v] of Object.entries(values)) { const el = lf.querySelector(`[data-role="${role}"]`); if (el) el.value = v; }
        lf.closest('details').open = true;
        lf.querySelector('[data-role="l-basis"]').focus();
        msg('Loss form filled from this receipt. Choose the basis, check the values and add the loss yourself.', 'success');
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.15.02: what happened to the money. Frozen or seized is never shown as recovered.
  const recoveryUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/recoveries';
  const STAGE_LABEL = {frozen: 'Frozen', seized: 'Seized by an authority', returned: 'Returned to the client', released: 'Released, not returned'};
  function recoveryHtml(d) {
    const items = d.items || [], s = d.summary || {by_asset: [], issues: []};
    const open = items.filter(x => !x.withdrawn_at && (x.next_stages || []).length);
    return '<details' + (items.length ? ' open' : '') + '><summary>Recovery outcomes</summary>' +
      (items.length ? '<div class="tablewrap"><table style="margin-top:4px"><thead><tr><th>Asset</th><th>Network</th><th>Confirmed loss</th><th>Frozen</th><th>Seized</th><th>Returned</th><th>Released</th><th>Recovered</th></tr></thead><tbody>' +
        s.by_asset.map(g => `<tr><td>${esc(g.asset)}</td><td>${esc(g.network || '—')}</td><td>${esc(g.confirmed_loss)}</td><td>${esc(g.frozen)}</td><td>${esc(g.seized)}</td><td>${esc(g.returned)}</td><td>${esc(g.released)}</td><td>${g.recovered_percent == null ? '—' : esc(g.recovered_percent) + '%'}</td></tr>`).join('') +
        '</tbody></table></div>' : '<p class="hint">No outcomes recorded yet.</p>') +
      ((s.issues || []).length ? '<ul style="margin:4px 0 0 18px">' + s.issues.map(i => `<li>${esc(i)}</li>`).join('') + '</ul>' : '') +
      (items.length ? '<ul style="margin:4px 0 0 18px">' + items.map(x => `<li${x.withdrawn_at ? ' style="text-decoration:line-through"' : ''}>${esc(x.occurred_on)} · ${esc(STAGE_LABEL[x.stage] || x.stage)} · ${esc(x.amount)} ${esc(x.asset)}` +
        `${x.network ? ' on ' + esc(x.network) : ''}${x.held_by ? ' · ' + esc(x.held_by) : ''} · ${esc(x.evidence)}${x.tx_hash ? ' · <span class="mono">' + esc(x.tx_hash) + '</span>' : ''}` +
        (x.withdrawn_at ? ` <span class="hint">(withdrawn: ${esc(x.withdraw_reason || '')})</span>` : ` <button class="secondary" type="button" data-recovery-withdraw="${esc(x.id)}">Withdraw</button>`) + '</li>').join('') + '</ul>' : '') +
      '<form data-role="recovery-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
      '<input class="field" type="date" required aria-label="Outcome date" data-role="r-date">' +
      '<select class="field" aria-label="Outcome" data-role="r-stage">' + Object.entries(STAGE_LABEL).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
      '<select class="field" aria-label="Continues an earlier entry" data-role="r-follows"><option value="">New amount</option>' + open.map(x => `<option value="${esc(x.id)}">Continues: ${esc(STAGE_LABEL[x.stage])} ${esc(x.remaining)} ${esc(x.asset)} (${esc(x.occurred_on)})</option>`).join('') + '</select>' +
      '<input class="field" required inputmode="decimal" placeholder="Amount" aria-label="Outcome amount" data-role="r-amount" style="width:120px">' +
      '<input class="field" pattern="[A-Za-z0-9.]{1,15}" placeholder="Asset, e.g. USDT" aria-label="Outcome asset" data-role="r-asset" style="width:130px">' +
      '<input class="field" pattern="[a-z0-9-]{2,40}" placeholder="Network, e.g. tron" aria-label="Outcome network" data-role="r-net" style="width:140px">' +
      '<input class="field" maxlength="120" placeholder="Held or paid by" aria-label="Held or paid by" data-role="r-held" style="width:180px">' +
      '<input class="field" required minlength="3" maxlength="500" placeholder="Evidence: letter, order or exhibit number" aria-label="Outcome evidence" data-role="r-evidence" style="flex:1;min-width:220px">' +
      '<input class="field" maxlength="130" placeholder="Transaction hash (optional)" aria-label="Outcome transaction hash" data-role="r-tx" style="flex:1;min-width:220px">' +
      '<button type="submit">Add outcome</button></form>' +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="recovery-msg"></div></details>`;
  }
  function recoveryBody(get) {
    const body = {occurred_on: get('r-date'), stage: get('r-stage'), amount: get('r-amount'), evidence: get('r-evidence')};
    for (const [key, role] of [['follows', 'r-follows'], ['asset', 'r-asset'], ['network', 'r-net'], ['held_by', 'r-held'], ['tx_hash', 'r-tx']]) if (get(role)) body[key] = get(role);
    return body;
  }
  async function loadRecoveries(id, panel) {
    let box = panel.querySelector('[data-role="recoveries"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'recoveries'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = recoveryHtml(await api(recoveryUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="recovery-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="recovery-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(recoveryUrl(id), {method: 'POST', body: JSON.stringify(recoveryBody(r => f.querySelector(`[data-role="${r}"]`).value.trim()))}); loadRecoveries(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-recovery-withdraw]').forEach(b => b.addEventListener('click', async () => {
        const reason = (typeof prompt === 'function' ? prompt('Reason for withdrawing this outcome') : '') || '';
        if (reason.trim().length < 3) return;
        try { await api(recoveryUrl(id) + '/' + encodeURIComponent(b.dataset.recoveryWithdraw) + '/retract', {method: 'POST', body: JSON.stringify({reason: reason.trim()})}); loadRecoveries(id, panel); }
        catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = '<p class="hint">Recovery outcomes could not be loaded.</p>'; }
  }

  // S8.19.06: exhibit register; permanent EX-numbers for vault files and linked wallets or transactions.
  const exhibitUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/exhibits';
  const SOURCE_LABEL = {client: 'Client', exchange: 'Exchange', authority: 'Authority', investigator: 'Investigator', public_source: 'Public source', other: 'Other'};
  const INTEGRITY_LABEL = {intact: 'Intact at last check', not_verified_since_upload: 'Not checked since upload', not_applicable: 'On-chain reference'};
  function exhibitHtml(d) {
    const items = d.items || [];
    const open = d.unregistered || [];
    const target = x => x.kind === 'file'
      ? `${esc(x.file_name)} <span class="mono">sha256 ${esc(x.file_sha256)}</span>`
      : `${esc(x.kind)} <span class="mono">${esc(x.network)} ${esc(x.reference)}</span>`;
    return '<details' + (items.length ? ' open' : '') + '><summary>Exhibit register</summary>' +
      (items.length ? '<div class="tablewrap"><table style="margin-top:4px"><thead><tr><th>Exhibit</th><th>Title</th><th>Refers to</th><th>Source</th><th>Obtained</th><th>Integrity</th><th></th></tr></thead><tbody>' +
        items.map(x => `<tr${x.withdrawn_at ? ' style="text-decoration:line-through"' : ''}><td>${esc(x.label)}</td><td>${esc(x.title)}` +
          `${x.relevance ? '<br><span class="hint">' + esc(x.relevance) + '</span>' : ''}</td><td>${target(x)}${x.available ? '' : ' <b>(no longer available)</b>'}</td>` +
          `<td>${esc(SOURCE_LABEL[x.source] || x.source)}</td><td>${esc(x.obtained_on)}</td><td>${esc(INTEGRITY_LABEL[x.integrity] || x.integrity)}</td><td>` +
          (x.withdrawn_at ? `<span class="hint">withdrawn: ${esc(x.withdraw_reason || '')}</span>` : `<button class="secondary" type="button" data-exhibit-withdraw="${esc(x.id)}">Withdraw</button>`) +
          '</td></tr>').join('') + '</tbody></table></div>' : '<p class="hint">No exhibits registered yet.</p>') +
      ((d.issues || []).length ? '<p><b>To resolve</b></p><ul style="margin:2px 0 0 18px">' + d.issues.map(i => `<li>${esc(i.exhibit)}: ${esc(i.detail)}</li>`).join('') + '</ul>' : '') +
      (open.length ? '<form data-role="exhibit-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
        '<select class="field" required aria-label="Evidence to exhibit" data-role="x-target" style="flex:1;min-width:220px">' +
        open.map(u => `<option value="${esc(u.kind)}|${esc(u.target_id)}">${esc(u.kind)}: ${esc(u.name)}</option>`).join('') + '</select>' +
        '<input class="field" required minlength="3" maxlength="160" placeholder="Exhibit title" aria-label="Exhibit title" data-role="x-title" style="flex:1;min-width:200px">' +
        '<select class="field" aria-label="Supplied by" data-role="x-source">' + Object.entries(SOURCE_LABEL).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
        '<input class="field" type="date" required aria-label="Date obtained" data-role="x-date">' +
        '<input class="field" maxlength="500" placeholder="Why it matters" aria-label="Relevance" data-role="x-rel" style="flex:1;min-width:200px">' +
        `<button type="submit">Register as ${esc(d.next_label || 'exhibit')}</button></form>`
        : '<p class="hint">Upload evidence files or link wallets and transactions to the case to register them as exhibits.</p>') +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="exhibit-msg"></div></details>`;
  }
  function exhibitBody(get) {
    const [kind, target_id] = get('x-target').split('|');
    const body = {kind, target_id, title: get('x-title'), source: get('x-source'), obtained_on: get('x-date')};
    if (get('x-rel')) body.relevance = get('x-rel');
    return body;
  }
  async function loadExhibits(id, panel) {
    let box = panel.querySelector('[data-role="exhibits"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'exhibits'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = exhibitHtml(await api(exhibitUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="exhibit-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="exhibit-form"]');
      if (f) f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(exhibitUrl(id), {method: 'POST', body: JSON.stringify(exhibitBody(r => f.querySelector(`[data-role="${r}"]`).value.trim()))}); loadExhibits(id, panel); loadPreservation(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-exhibit-withdraw]').forEach(b => b.addEventListener('click', async () => {
        const reason = (typeof prompt === 'function' ? prompt('Reason for withdrawing this exhibit (its number is kept)') : '') || '';
        if (reason.trim().length < 3) return;
        try { await api(exhibitUrl(id) + '/' + encodeURIComponent(b.dataset.exhibitWithdraw) + '/retract', {method: 'POST', body: JSON.stringify({reason: reason.trim()})}); loadExhibits(id, panel); loadPreservation(id, panel); }
        catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.07: exchange preservation packets drafted from the exhibit register. AMLPro drafts; the case team sends.
  const preservationUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/preservation-packets';
  function citable(register) {
    return (register.items || []).filter(x => !x.withdrawn_at && x.available &&
      ['intact', 'not_applicable', 'not_verified_since_upload'].includes(x.integrity));
  }
  // S8.19.15: which labelled services to ask first. An order of work; the investigator confirms the service.
  function queueHtml(q) {
    if (!q || !(q.items || []).length) return '';
    return '<h4 style="margin:8px 0 4px">Ask these services first</h4><ol style="margin:0 0 0 18px">' + q.items.map(x =>
      `<li><b>${esc(x.service)}</b> <span class="mono">${esc(x.network)} ${esc(x.reference)}</span>${x.exhibit ? ' · ' + esc(x.exhibit) : ''}<br><span class="hint">${esc(x.reasons.join('; '))}. Label: ${esc(x.label_classification)}. ${esc(x.next_step)}.</span></li>`).join('') +
      `</ol><p class="hint">${esc(q.note)}</p>`;
  }
  function preservationHtml(d, register, queue) {
    const items = d.items || [];
    const usable = citable(register || {});
    const hasSubject = usable.some(x => x.kind !== 'file');
    const kinds = d.recipient_kinds || {};
    const records = d.record_options || {};
    const ref = x => x.kind === 'file' ? `${esc(x.file_name)}` : `${esc(x.network)} ${esc(x.reference)}`;
    return '<details' + (items.length ? ' open' : '') + '><summary>Preservation requests</summary>' + queueHtml(queue) +
      (queue === null ? '<p class="hint">The list of services to ask first could not be loaded. This does not mean there are none; reopen the case to retry.</p>' : '') +
      (items.length ? '<div class="tablewrap"><table style="margin-top:4px"><thead><tr><th>Version</th><th>Recipient</th><th>Exhibits</th><th>Prepared</th><th>SHA-256</th><th></th></tr></thead><tbody>' +
        items.map(p => `<tr><td>v${esc(p.version)}</td><td>${esc(p.recipient)}<br><span class="hint">${esc(kinds[p.recipient_kind] || p.recipient_kind)}</span></td>` +
          `<td>${esc((p.exhibit_ids || []).length)}</td><td>${esc(String(p.created_at || '').slice(0, 10))} ${esc(p.created_by)}</td>` +
          `<td class="mono">${esc(String(p.sha256 || '').slice(0, 16))}…</td>` +
          `<td><button class="secondary" type="button" data-packet-download="${esc(p.id)}">Download draft</button></td></tr>` +
          `<tr><td colspan="6"><details><summary class="hint">Show text</summary><pre style="white-space:pre-wrap">${esc(p.body_text)}</pre></details></td></tr>`).join('') +
        '</tbody></table></div>' : '<p class="hint">No preservation requests drafted yet.</p>') +
      (hasSubject ? '<form data-role="packet-form" style="margin-top:6px">' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
        '<input class="field" required minlength="2" maxlength="120" placeholder="Service name, as you will address it" aria-label="Recipient service" data-role="p-recipient" style="flex:1;min-width:220px">' +
        '<select class="field" aria-label="Type of service" data-role="p-kind">' + Object.entries(kinds).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('') + '</select>' +
        '<input class="field" maxlength="200" placeholder="Police or requester reference (optional)" aria-label="Requester reference" data-role="p-ref" style="flex:1;min-width:200px"></div>' +
        '<fieldset style="margin-top:6px"><legend>Exhibits to cite</legend>' +
        usable.map(x => `<label style="display:block"><input type="checkbox" data-packet-exhibit="${esc(x.id)}"${x.kind !== 'file' ? ' checked' : ''}> ${esc(x.label)} ${esc(x.kind)}: ${ref(x)} <span class="hint">${esc(x.title)}</span></label>`).join('') +
        '</fieldset><fieldset style="margin-top:6px"><legend>Records to preserve</legend>' +
        Object.entries(records).map(([k, v]) => `<label style="display:block"><input type="checkbox" checked data-packet-record="${esc(k)}"> ${esc(v)}</label>`).join('') +
        '</fieldset><button type="submit" style="margin-top:6px">Draft preservation request</button></form>'
        : '<p class="hint">Register the deposit wallets or transactions as exhibits first; a request cites them by exhibit number.</p>') +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="packet-msg"></div></details>`;
  }
  function preservationBody(form) {
    const val = r => form.querySelector(`[data-role="${r}"]`).value.trim();
    const body = {recipient: val('p-recipient'), recipient_kind: val('p-kind'),
      exhibit_ids: [...form.querySelectorAll('[data-packet-exhibit]')].filter(c => c.checked).map(c => c.dataset.packetExhibit),
      records: [...form.querySelectorAll('[data-packet-record]')].filter(c => c.checked).map(c => c.dataset.packetRecord)};
    if (val('p-ref')) body.requester_reference = val('p-ref');
    return body;
  }
  function packetFileName(p) {
    return 'preservation-request-v' + String(p.version) + '-' + String(p.recipient || 'service').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) + '.txt';
  }
  async function loadPreservation(id, panel) {
    let box = panel.querySelector('[data-role="preservation"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'preservation'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      const [d, register, queue] = await Promise.all([api(preservationUrl(id)), api(exhibitUrl(id)), api(preservationUrl(id).replace(/packets$/, 'queue')).catch(() => null)]);
      box.innerHTML = preservationHtml(d, register, queue);
      const fail = e => { const m = box.querySelector('[data-role="packet-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="packet-form"]');
      if (f) f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(preservationUrl(id), {method: 'POST', body: JSON.stringify(preservationBody(f))}); loadPreservation(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-packet-download]').forEach(b => b.addEventListener('click', () => {
        const p = (d.items || []).find(x => x.id === b.dataset.packetDownload);
        if (!p) return;
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([p.body_text], {type: 'text/plain;charset=utf-8'}));
        a.download = packetFileName(p);
        document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.09: referrals the case team made to authorities outside AMLPro, and every update received or sent.
  const authorityUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/authority-referrals';
  const AUTH_KIND = {police: 'Police', cybercrime_unit: 'Cybercrime unit or portal', regulator: 'Regulator', prosecutor: 'Prosecutor', court: 'Court', other: 'Other authority'};
  const AUTH_UPDATE = {acknowledged: 'Acknowledged', information_requested: 'Information requested', information_provided: 'Information provided',
    follow_up_sent: 'Follow-up sent', under_investigation: 'Under investigation', declined: 'Declined', closed: 'Closed'};
  function authorityStatus(st) {
    if (st.status === 'withdrawn') return 'Withdrawn';
    const label = st.status === 'submitted' ? 'Submitted' : (AUTH_UPDATE[st.status] || st.status);
    if (!st.open) return label;
    if (st.waiting_on === 'case_team') return label + ' · reply needed from the case team';
    return label + ' · follow up ' + (st.overdue_days > 0 ? 'overdue by ' + st.overdue_days + ' day(s)' : 'due ' + st.follow_up_due_on);
  }
  function authorityHtml(d) {
    const items = d.items || [], s = d.summary || {follow_up_overdue: [], reply_needed: []};
    const open = items.filter(r => r.state && r.state.open);
    return '<details' + (items.length ? ' open' : '') + '><summary>Authority referrals</summary>' +
      (items.length ? `<p class="hint">${esc(s.open || 0)} open · ${esc(s.closed || 0)} closed` +
        `${(s.reply_needed || []).length ? ' · <b>' + esc(s.reply_needed.length) + ' waiting on the case team</b>' : ''}` +
        `${(s.follow_up_overdue || []).length ? ' · <b>' + esc(s.follow_up_overdue.length) + ' follow-up overdue</b>' : ''}</p>` +
        '<ul style="margin:4px 0 0 18px">' + items.map(r => `<li${r.state.status === 'withdrawn' ? ' style="text-decoration:line-through"' : ''}>` +
          `<b>${esc(r.authority)}</b> (${esc(AUTH_KIND[r.kind] || r.kind)}${r.jurisdiction ? ', ' + esc(r.jurisdiction) : ''}) · submitted ${esc(r.submitted_on)}` +
          `${r.channel ? ' via ' + esc(r.channel) : ''}${r.state.references.length ? ' · ref ' + r.state.references.map(esc).join(', ') : ''} · ${esc(authorityStatus(r.state))}` +
          (r.state.status === 'withdrawn' ? ` <span class="hint">(withdrawn: ${esc(r.withdraw_reason || '')})</span>` : ` <button class="secondary" type="button" data-authority-withdraw="${esc(r.id)}">Withdraw</button>`) +
          ((r.updates || []).length ? '<ul style="margin:2px 0 0 18px">' + r.updates.map(u => `<li>${esc(u.occurred_on)} · ${esc(AUTH_UPDATE[u.kind] || u.kind)} · ${esc(u.summary)}` +
            `${u.reference ? ' · ref ' + esc(u.reference) : ''}</li>`).join('') + '</ul>' : '') + '</li>').join('') + '</ul>'
        : '<p class="hint">No referrals recorded yet.</p>') +
      '<form data-role="authority-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
      '<input class="field" required minlength="2" maxlength="160" placeholder="Authority, e.g. district cyber cell" aria-label="Authority" data-role="a-name" style="flex:1;min-width:200px">' +
      '<select class="field" aria-label="Kind of authority" data-role="a-kind">' + Object.entries(AUTH_KIND).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
      '<input class="field" type="date" required aria-label="Submitted on" data-role="a-date">' +
      '<input class="field" pattern="[A-Z]{2}" maxlength="2" placeholder="IN" aria-label="Country code" data-role="a-jur" style="width:60px">' +
      '<input class="field" maxlength="120" placeholder="Their reference number" aria-label="Authority reference" data-role="a-ref" style="width:180px">' +
      '<input class="field" maxlength="120" placeholder="How submitted" aria-label="How submitted" data-role="a-channel" style="width:150px">' +
      '<input class="field" type="number" min="1" max="365" value="30" aria-label="Follow up after days" data-role="a-days" style="width:80px">' +
      '<button type="submit">Record referral</button></form>' +
      (open.length ? '<form data-role="authority-update-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
        '<select class="field" aria-label="Referral" data-role="u-ref">' + open.map(r => `<option value="${esc(r.id)}">${esc(r.authority)} (${esc(r.submitted_on)})</option>`).join('') + '</select>' +
        '<input class="field" type="date" required aria-label="Update date" data-role="u-date">' +
        '<select class="field" aria-label="Update" data-role="u-kind">' + Object.entries(AUTH_UPDATE).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
        '<input class="field" required minlength="3" maxlength="1000" placeholder="What was received or sent" aria-label="Update summary" data-role="u-summary" style="flex:1;min-width:220px">' +
        '<input class="field" maxlength="120" placeholder="New reference, e.g. FIR number" aria-label="Update reference" data-role="u-reference" style="width:180px">' +
        '<button type="submit">Add update</button></form>' : '') +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="authority-msg"></div></details>`;
  }
  function authorityBody(get) {
    const body = {authority: get('a-name'), kind: get('a-kind'), submitted_on: get('a-date'), follow_up_days: Number(get('a-days') || 30)};
    for (const [key, role] of [['jurisdiction', 'a-jur'], ['reference', 'a-ref'], ['channel', 'a-channel']]) {
      const v = get(role);
      if (v) body[key] = key === 'jurisdiction' ? v.toUpperCase() : v;
    }
    return body;
  }
  function authorityUpdateBody(get) {
    const body = {occurred_on: get('u-date'), kind: get('u-kind'), summary: get('u-summary')};
    if (get('u-reference')) body.reference = get('u-reference');
    return body;
  }
  async function loadAuthority(id, panel) {
    let box = panel.querySelector('[data-role="authority"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'authority'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = authorityHtml(await api(authorityUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="authority-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="authority-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(authorityUrl(id), {method: 'POST', body: JSON.stringify(authorityBody(r => f.querySelector(`[data-role="${r}"]`).value.trim()))}); loadAuthority(id, panel); }
        catch (e) { fail(e); }
      };
      const u = box.querySelector('[data-role="authority-update-form"]');
      if (u) u.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => u.querySelector(`[data-role="${r}"]`).value.trim();
        try { await api(authorityUrl(id) + '/' + encodeURIComponent(get('u-ref')) + '/updates', {method: 'POST', body: JSON.stringify(authorityUpdateBody(get))}); loadAuthority(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-authority-withdraw]').forEach(b => b.addEventListener('click', async () => {
        const reason = (typeof prompt === 'function' ? prompt('Reason for withdrawing this referral record') : '') || '';
        if (reason.trim().length < 3) return;
        try { await api(authorityUrl(id) + '/' + encodeURIComponent(b.dataset.authorityWithdraw) + '/retract', {method: 'POST', body: JSON.stringify({reason: reason.trim()})}); loadAuthority(id, panel); }
        catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.16: referrals to outside counsel, the client's consent, exhibits shared and every update. AMLPro gives no legal advice.
  const counselUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/counsel-referrals';
  const COUNSEL_PURPOSE = {civil_recovery: 'Civil recovery', asset_freezing: 'Asset freezing application', criminal_complaint: 'Criminal complaint support',
    insolvency: 'Insolvency', regulatory: 'Regulatory matter', advice: 'Advice', other: 'Other'};
  const COUNSEL_CONSENT = {signed_letter: 'Signed letter', email: 'Email', recorded_call: 'Recorded call', in_person: 'In person', other: 'Other'};
  const COUNSEL_UPDATE = {conflict_check: 'Conflict check', accepted: 'Accepted', information_requested: 'Information requested',
    information_provided: 'Information provided', advice_received: 'Advice received', action_filed: 'Action filed (as reported by counsel)',
    follow_up_sent: 'Follow-up sent', declined: 'Declined', closed: 'Closed'};
  function counselStatus(st) {
    if (st.status === 'withdrawn') return 'Withdrawn';
    const label = st.status === 'referred' ? 'Referred' : (COUNSEL_UPDATE[st.status] || st.status);
    if (!st.open) return label;
    if (st.waiting_on === 'case_team') return label + ' · reply needed from the case team';
    return label + ' · follow up ' + (st.overdue_days > 0 ? 'overdue by ' + st.overdue_days + ' day(s)' : 'due ' + st.follow_up_due_on);
  }
  function counselHtml(d) {
    const items = d.items || [], s = d.summary || {}, exhibits = d.exhibits || [];
    const open = items.filter(r => r.state && r.state.open);
    const tell = s.tell_counsel_exhibit_withdrawn || [];
    return '<details' + (items.length ? ' open' : '') + '><summary>Counsel referrals</summary>' +
      (items.length ? `<p class="hint">${esc(s.open || 0)} open · ${esc(s.closed || 0)} closed` +
        `${(s.reply_needed || []).length ? ' · <b>' + esc(s.reply_needed.length) + ' waiting on the case team</b>' : ''}` +
        `${(s.follow_up_overdue || []).length ? ' · <b>' + esc(s.follow_up_overdue.length) + ' follow-up overdue</b>' : ''}</p>` +
        (tell.length ? '<p class="message error">Tell counsel: ' + tell.map(t => `${esc(t.counsel)} was sent ${t.exhibits.map(esc).join(', ')}, since withdrawn from the register`).join('; ') + '.</p>' : '') +
        '<ul style="margin:4px 0 0 18px">' + items.map(r => `<li${r.state.status === 'withdrawn' ? ' style="text-decoration:line-through"' : ''}>` +
          `<b>${esc(r.counsel)}</b> (${esc(COUNSEL_PURPOSE[r.purpose] || r.purpose)}${r.jurisdiction ? ', ' + esc(r.jurisdiction) : ''}) · referred ${esc(r.referred_on)}` +
          ` · client consent ${esc(r.consent_on)} by ${esc(COUNSEL_CONSENT[r.consent_method] || r.consent_method)}` +
          `${r.state.references.length ? ' · ref ' + r.state.references.map(esc).join(', ') : ''} · ${esc(counselStatus(r.state))}` +
          ((r.shared_exhibits || []).length ? '<br><span class="hint">Exhibits shared: ' + r.shared_exhibits.map(x => esc(x.label) + ' ' + esc(x.title) +
            (x.withdrawn_since_shared ? ' <b>(withdrawn since)</b>' : '')).join('; ') + '</span>' : '') +
          (r.state.status === 'withdrawn' ? ` <span class="hint">(withdrawn: ${esc(r.withdraw_reason || '')})</span>` : ` <button class="secondary" type="button" data-counsel-withdraw="${esc(r.id)}">Withdraw</button>`) +
          ((r.updates || []).length ? '<ul style="margin:2px 0 0 18px">' + r.updates.map(u => `<li>${esc(u.occurred_on)} · ${esc(COUNSEL_UPDATE[u.kind] || u.kind)} · ${esc(u.summary)}` +
            `${u.reference ? ' · ref ' + esc(u.reference) : ''}</li>`).join('') + '</ul>' : '') + '</li>').join('') + '</ul>'
        : '<p class="hint">No counsel referrals recorded yet.</p>') +
      '<form data-role="counsel-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
      '<input class="field" required minlength="2" maxlength="160" placeholder="Counsel or firm" aria-label="Counsel or firm" data-role="c-name" style="flex:1;min-width:200px">' +
      '<select class="field" aria-label="Purpose" data-role="c-purpose">' + Object.entries(COUNSEL_PURPOSE).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
      '<label class="hint">Referred <input class="field" type="date" required aria-label="Referred on" data-role="c-date"></label>' +
      '<label class="hint">Client consent <input class="field" type="date" required aria-label="Client consent date" data-role="c-consent"></label>' +
      '<select class="field" aria-label="How consent was given" data-role="c-method">' + Object.entries(COUNSEL_CONSENT).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
      '<input class="field" pattern="[A-Z]{2}" maxlength="2" placeholder="GB" aria-label="Country code" data-role="c-jur" style="width:60px">' +
      '<input class="field" maxlength="120" placeholder="Counsel matter reference" aria-label="Counsel reference" data-role="c-ref" style="width:180px">' +
      '<input class="field" type="number" min="1" max="365" value="21" aria-label="Follow up after days" data-role="c-days" style="width:80px">' +
      (exhibits.length ? '<select class="field" multiple size="3" aria-label="Exhibits shared with counsel" data-role="c-exhibits" style="min-width:220px">' +
        exhibits.map(x => `<option value="${esc(x.number)}">${esc(x.label)} ${esc(x.title)}</option>`).join('') + '</select>' : '') +
      '<button type="submit">Record referral</button></form>' +
      (open.length ? '<form data-role="counsel-update-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">' +
        '<select class="field" aria-label="Referral" data-role="cu-ref">' + open.map(r => `<option value="${esc(r.id)}">${esc(r.counsel)} (${esc(r.referred_on)})</option>`).join('') + '</select>' +
        '<input class="field" type="date" required aria-label="Update date" data-role="cu-date">' +
        '<select class="field" aria-label="Update" data-role="cu-kind">' + Object.entries(COUNSEL_UPDATE).map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '</select>' +
        '<input class="field" required minlength="3" maxlength="500" placeholder="What happened (not the advice itself)" aria-label="Update summary" data-role="cu-summary" style="flex:1;min-width:220px">' +
        '<input class="field" maxlength="120" placeholder="Reference, e.g. claim number" aria-label="Update reference" data-role="cu-reference" style="width:180px">' +
        '<button type="submit">Add update</button></form>' : '') +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="counsel-msg"></div></details>`;
  }
  function counselBody(get, exhibits) {
    const body = {counsel: get('c-name'), purpose: get('c-purpose'), referred_on: get('c-date'), consent_on: get('c-consent'),
      consent_method: get('c-method'), follow_up_days: Number(get('c-days') || 21)};
    for (const [key, role] of [['jurisdiction', 'c-jur'], ['reference', 'c-ref']]) {
      const v = get(role);
      if (v) body[key] = key === 'jurisdiction' ? v.toUpperCase() : v;
    }
    if (exhibits && exhibits.length) body.exhibits = exhibits.map(Number);
    return body;
  }
  function counselUpdateBody(get) {
    const body = {occurred_on: get('cu-date'), kind: get('cu-kind'), summary: get('cu-summary')};
    if (get('cu-reference')) body.reference = get('cu-reference');
    return body;
  }
  async function loadCounsel(id, panel) {
    let box = panel.querySelector('[data-role="counsel"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'counsel'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = counselHtml(await api(counselUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="counsel-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="counsel-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        const sel = f.querySelector('[data-role="c-exhibits"]');
        const picked = sel ? Array.from(sel.selectedOptions).map(o => o.value) : [];
        try { await api(counselUrl(id), {method: 'POST', body: JSON.stringify(counselBody(r => f.querySelector(`[data-role="${r}"]`).value.trim(), picked))}); loadCounsel(id, panel); }
        catch (e) { fail(e); }
      };
      const u = box.querySelector('[data-role="counsel-update-form"]');
      if (u) u.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => u.querySelector(`[data-role="${r}"]`).value.trim();
        try { await api(counselUrl(id) + '/' + encodeURIComponent(get('cu-ref')) + '/updates', {method: 'POST', body: JSON.stringify(counselUpdateBody(get))}); loadCounsel(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-counsel-withdraw]').forEach(b => b.addEventListener('click', async () => {
        const reason = (typeof prompt === 'function' ? prompt('Reason for withdrawing this counsel referral record') : '') || '';
        if (reason.trim().length < 3) return;
        try { await api(counselUrl(id) + '/' + encodeURIComponent(b.dataset.counselWithdraw) + '/retract', {method: 'POST', body: JSON.stringify({reason: reason.trim()})}); loadCounsel(id, panel); }
        catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.08: police and authority referral documents drafted from the case record. AMLPro drafts; the case team files.
  const referralDocUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/referral-documents';
  function referralDocHtml(d, register, authority) {
    const items = d.items || [];
    const usable = citable(register || {});
    const hasSubject = usable.some(x => x.kind !== 'file');
    const kinds = d.authority_kinds || {};
    const by = d.statement_by || {};
    const refs = ((authority || {}).items || []).filter(r => !r.withdrawn_at && (!r.state || r.state.status !== 'withdrawn'));
    const ref = x => x.kind === 'file' ? `${esc(x.file_name)}` : `${esc(x.network)} ${esc(x.reference)}`;
    return '<details' + (items.length ? ' open' : '') + '><summary>Referral documents</summary>' +
      (items.length ? '<div class="tablewrap"><table style="margin-top:4px"><thead><tr><th>Version</th><th>Authority</th><th>Exhibits</th><th>Prepared</th><th>SHA-256</th><th></th></tr></thead><tbody>' +
        items.map(p => `<tr><td>v${esc(p.version)}</td><td>${esc(p.authority)}<br><span class="hint">${esc(kinds[p.authority_kind] || p.authority_kind)}${p.jurisdiction ? ', ' + esc(p.jurisdiction) : ''}</span></td>` +
          `<td>${esc((p.exhibit_ids || []).length)}</td><td>${esc(String(p.created_at || '').slice(0, 10))} ${esc(p.created_by)}</td>` +
          `<td class="mono">${esc(String(p.sha256 || '').slice(0, 16))}…</td>` +
          `<td><button class="secondary" type="button" data-refdoc-download="${esc(p.id)}">Download draft</button></td></tr>` +
          `<tr><td colspan="6"><details><summary class="hint">Show text</summary><pre style="white-space:pre-wrap">${esc(p.body_text)}</pre></details></td></tr>`).join('') +
        '</tbody></table></div>' : '<p class="hint">No referral documents drafted yet.</p>') +
      (hasSubject ? '<form data-role="refdoc-form" style="margin-top:6px">' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
        '<input class="field" required minlength="2" maxlength="160" placeholder="Authority, e.g. district cyber cell" aria-label="Authority" data-role="r-authority" style="flex:1;min-width:220px">' +
        '<select class="field" aria-label="Kind of authority" data-role="r-kind">' + Object.entries(kinds).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('') + '</select>' +
        '<input class="field" pattern="[A-Z]{2}" maxlength="2" placeholder="IN" aria-label="Country code" data-role="r-jur" style="width:60px">' +
        '<select class="field" aria-label="Statement written by" data-role="r-by">' + Object.entries(by).map(([k, v]) => `<option value="${esc(k)}">Statement by ${esc(v)}</option>`).join('') + '</select>' +
        (refs.length ? '<select class="field" aria-label="Supplements an earlier referral" data-role="r-referral"><option value="">New referral (not a supplement)</option>' +
          refs.map(r => `<option value="${esc(r.id)}">Supplements ${esc(r.authority)} (${esc(r.submitted_on)})</option>`).join('') + '</select>' : '') +
        '</div><textarea class="field" required minlength="20" maxlength="6000" rows="5" style="width:100%;margin-top:6px" placeholder="What happened, in the complainant\'s own words" aria-label="Statement" data-role="r-statement"></textarea>' +
        '<fieldset style="margin-top:6px"><legend>Exhibits to cite</legend>' +
        usable.map(x => `<label style="display:block"><input type="checkbox" data-refdoc-exhibit="${esc(x.id)}" checked> ${esc(x.label)} ${esc(x.kind)}: ${ref(x)} <span class="hint">${esc(x.title)}</span></label>`).join('') +
        '</fieldset><label style="display:block;margin-top:6px"><input type="checkbox" checked data-role="r-preservation"> List the preservation requests drafted for this case</label>' +
        '<button type="submit" style="margin-top:6px">Draft referral document</button></form>'
        : '<p class="hint">Register the loss transactions or receiving wallets as exhibits first; the document cites them by exhibit number.</p>') +
      (authority === null ? '<p class="hint">Earlier authority referrals could not be loaded, so none can be marked as supplemented. Reopen the case to retry.</p>' : '') +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="refdoc-msg"></div></details>`;
  }
  function referralDocBody(form) {
    const el = r => form.querySelector(`[data-role="${r}"]`);
    const val = r => (el(r) ? el(r).value.trim() : '');
    const body = {authority: val('r-authority'), authority_kind: val('r-kind'), statement: el('r-statement').value,
      statement_by: val('r-by'), exhibit_ids: [...form.querySelectorAll('[data-refdoc-exhibit]')].filter(c => c.checked).map(c => c.dataset.refdocExhibit),
      include_preservation: !!el('r-preservation').checked};
    if (val('r-jur')) body.jurisdiction = val('r-jur').toUpperCase();
    if (val('r-referral')) body.referral_id = val('r-referral');
    return body;
  }
  function referralDocFileName(p) {
    return 'referral-document-v' + String(p.version) + '-' + String(p.authority || 'authority').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) + '.txt';
  }
  async function loadReferralDocs(id, panel) {
    let box = panel.querySelector('[data-role="referral-docs"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'referral-docs'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      const [d, register, authority] = await Promise.all([api(referralDocUrl(id)), api(exhibitUrl(id)), api(authorityUrl(id)).catch(() => null)]);
      box.innerHTML = referralDocHtml(d, register, authority);
      const fail = e => { const m = box.querySelector('[data-role="refdoc-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="refdoc-form"]');
      if (f) f.onsubmit = async ev => {
        ev.preventDefault();
        try { await api(referralDocUrl(id), {method: 'POST', body: JSON.stringify(referralDocBody(f))}); loadReferralDocs(id, panel); }
        catch (e) { fail(e); }
      };
      box.querySelectorAll('[data-refdoc-download]').forEach(b => b.addEventListener('click', () => {
        const p = (d.items || []).find(x => x.id === b.dataset.refdocDownload);
        if (!p) return;
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([p.body_text], {type: 'text/plain;charset=utf-8'}));
        a.download = referralDocFileName(p);
        document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.01: structured client intake, versioned, holding no person identifiers, compared with what the case holds.
  const intakeUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/client-intake';
  const INTAKE_TYPE = {investment_scam: 'Investment scam', romance_investment_scam: 'Romance investment scam', impersonation: 'Impersonation',
    phishing_or_wallet_drainer: 'Phishing or wallet drainer', account_takeover: 'Account takeover', fake_exchange_or_app: 'Fake exchange or app',
    recovery_scam: 'Recovery scam', extortion_or_ransomware: 'Extortion or ransomware', theft_or_hack: 'Theft or hack', other: 'Other'};
  const INTAKE_BY = {victim: 'Victim', family_member: 'Family member', legal_representative: 'Legal representative', company: 'Company', law_firm: 'Law firm', other: 'Other'};
  const INTAKE_AUTH = {client_instruction: 'Client instruction', power_of_attorney: 'Power of attorney', company_authorisation: 'Company authorisation',
    authority_request: 'Request from an authority', other: 'Other (describe)'};
  const INTAKE_CHANNEL = {social_media: 'Social media', messaging_app: 'Messaging app', dating_app: 'Dating app', email: 'E-mail', phone_or_sms: 'Phone or SMS',
    search_or_advert: 'Search result or advert', website: 'Website', in_person: 'In person', unknown: 'Unknown'};
  const INTAKE_PAY = {own_wallet_transfer: 'From own wallet', exchange_withdrawal: 'Exchange withdrawal', crypto_atm: 'Crypto ATM',
    bank_transfer_to_seller: 'Bank transfer to a seller', card_purchase: 'Card purchase', peer_to_peer_trade: 'Peer-to-peer trade', other: 'Other'};
  const INTAKE_BODY = {police: 'Police', national_cybercrime_portal: 'National cybercrime portal', exchange: 'Exchange', bank: 'Bank', regulator: 'Regulator', other: 'Other'};
  const INTAKE_FIELD = {incident_type: 'incident type', reported_by: 'reported by', authority_basis: 'authority', authority_note: 'authority note',
    client_reference: 'client reference', first_contact_channel: 'first contact channel', first_contact_on: 'first contact date',
    first_payment_on: 'first payment date', last_payment_on: 'last payment date', discovered_on: 'discovery date', payment_methods: 'payment methods',
    networks_mentioned: 'networks mentioned', reported_elsewhere: 'reported elsewhere', prior_reports: 'prior reports', narrative: 'narrative'};
  const INTAKE_WHY = {before_first_payment: 'before the first reported payment', after_last_payment: 'after the last reported payment'};
  const INTAKE_REPORT_ROWS = 3;
  const opts = (map, cur) => Object.entries(map).map(([k, t]) => `<option value="${k}"${cur === k ? ' selected' : ''}>${esc(t)}</option>`).join('');
  function intakeHtml(d) {
    const cur = d.current, chk = d.checks, nets = (d.options || {}).networks || [];
    let view = '<p class="hint">No client intake recorded yet.</p>';
    if (cur) {
      const reports = cur.prior_reports || [];
      view = `<p><b>V${esc(cur.version)}</b> · ${esc(INTAKE_TYPE[cur.incident_type] || cur.incident_type)} · reported by ${esc(INTAKE_BY[cur.reported_by] || cur.reported_by)}` +
        ` · authority: ${esc(INTAKE_AUTH[cur.authority_basis] || cur.authority_basis)}${cur.authority_note ? ' (' + esc(cur.authority_note) + ')' : ''}` +
        `${cur.client_reference ? ' · ref ' + esc(cur.client_reference) : ''} · saved ${esc(String(cur.created_at || '').slice(0, 10))} by ${esc(cur.created_by)}</p>` +
        `<p>First contact: ${esc(INTAKE_CHANNEL[cur.first_contact_channel] || cur.first_contact_channel)} on ${esc(cur.first_contact_on || 'not given')}` +
        ` · payments ${esc(cur.first_payment_on || 'not given')} to ${esc(cur.last_payment_on || 'not given')} · discovered ${esc(cur.discovered_on || 'not given')}</p>` +
        `<p>Paid by: ${(cur.payment_methods || []).map(m => esc(INTAKE_PAY[m] || m)).join(', ')}` +
        ` · networks mentioned: ${(cur.networks_mentioned || []).length ? cur.networks_mentioned.map(esc).join(', ') : 'none'}</p>` +
        '<p>Reported elsewhere: ' + (cur.reported_elsewhere === 'yes' ? reports.map(r => esc(INTAKE_BODY[r.body] || r.body) +
          (r.reference ? ' ref ' + esc(r.reference) : '') + (r.reported_on ? ' on ' + esc(r.reported_on) : '')).join('; ') : esc(cur.reported_elsewhere)) + '</p>' +
        `<p><b>Client's account (unverified, as told)</b>: ${esc(cur.narrative)}</p>`;
      if (chk) {
        const outE = chk.losses_outside_payment_period || [], outN = chk.networks_not_mentioned || [], miss = chk.missing_details || [];
        view += '<p><b>Follow-up with the client</b>: ' + (chk.follow_up_needed ? 'questions to ask before relying on the intake' : 'nothing to follow up from these checks') + '</p>' +
          '<ul style="margin:2px 0 0 18px">' +
          (chk.no_loss_entries ? '<li>No loss schedule entries yet</li>' : '') +
          outE.map(e => `<li>Loss ${esc(e.occurred_on)} ${esc(e.asset)}: ${e.reasons.map(r => esc(INTAKE_WHY[r] || r)).join(', ')}</li>`).join('') +
          outN.map(n => `<li>${esc(n.kind === 'loss_entry' ? 'Loss entry' : n.kind)} on ${esc(n.network)}: network the client did not mention</li>`).join('') +
          (chk.payments_after_discovery ? '<li>Payments reported after the loss was discovered (ask whether a recovery or release fee was requested)</li>' : '') +
          (miss.length ? `<li>Not given yet: ${miss.map(f => esc(INTAKE_FIELD[f] || f)).join(', ')}</li>` : '') + '</ul>';
      }
      if ((d.versions || []).length > 1) {
        view += '<details><summary>Earlier versions</summary><ul style="margin:2px 0 0 18px">' + d.versions.slice(1).map(v =>
          `<li>V${esc(v.version)} · ${esc(String(v.created_at || '').slice(0, 10))} by ${esc(v.created_by)}` +
          `${v.changed && v.changed.length ? ' · changed ' + v.changed.map(c => esc(INTAKE_FIELD[c] || c)).join(', ') : ''}${v.change_reason ? ' · ' + esc(v.change_reason) : ''}</li>`).join('') + '</ul></details>';
      }
      if (cur.version > 1) view += `<p class="hint">V${esc(cur.version)} changed ${(cur.changed || []).map(c => esc(INTAKE_FIELD[c] || c)).join(', ')}: ${esc(cur.change_reason)}</p>`;
    }
    const v = cur || {payment_methods: [], networks_mentioned: [], prior_reports: [], reported_elsewhere: 'unknown'};
    const date = (role, label, val) => `<label>${label} <input class="field" type="date" aria-label="${label}" data-role="${role}" value="${esc(val || '')}"></label>`;
    const reportRow = i => { const r = (v.prior_reports || [])[i] || {};
      return `<div style="display:flex;gap:6px;flex-wrap:wrap" data-intake-report="${i}"><select class="field" aria-label="Reported to ${i + 1}" data-role="r-body"><option value="">Reported to…</option>${opts(INTAKE_BODY, r.body)}</select>` +
        `<input class="field" maxlength="80" placeholder="Acknowledgement reference" aria-label="Report reference ${i + 1}" data-role="r-ref" value="${esc(r.reference || '')}">` +
        `<input class="field" type="date" aria-label="Report date ${i + 1}" data-role="r-date" value="${esc(r.reported_on || '')}"></div>`; };
    const form = '<form data-role="intake-form" style="display:grid;gap:6px;margin-top:6px">' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
      `<select class="field" aria-label="Incident type" data-role="i-type">${opts(INTAKE_TYPE, v.incident_type)}</select>` +
      `<select class="field" aria-label="Reported by" data-role="i-by">${opts(INTAKE_BY, v.reported_by)}</select>` +
      `<select class="field" aria-label="Authority to act" data-role="i-auth">${opts(INTAKE_AUTH, v.authority_basis)}</select>` +
      `<input class="field" maxlength="500" placeholder="Authority note (required for Other)" aria-label="Authority note" data-role="i-auth-note" value="${esc(v.authority_note || '')}">` +
      `<input class="field" maxlength="60" placeholder="Client file reference (no names)" aria-label="Client reference" data-role="i-ref" value="${esc(v.client_reference || '')}"></div>` +
      '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">' +
      `<select class="field" aria-label="First contact channel" data-role="i-channel">${opts(INTAKE_CHANNEL, v.first_contact_channel)}</select>` +
      date('i-contact', 'First contact', v.first_contact_on) + date('i-first', 'First payment', v.first_payment_on) +
      date('i-last', 'Last payment', v.last_payment_on) + date('i-found', 'Discovered', v.discovered_on) + '</div>' +
      '<fieldset style="display:flex;gap:10px;flex-wrap:wrap"><legend>How the client paid</legend>' + Object.entries(INTAKE_PAY).map(([k, t]) =>
        `<label><input type="checkbox" data-intake-pay="${k}"${v.payment_methods.includes(k) ? ' checked' : ''}> ${esc(t)}</label>`).join('') + '</fieldset>' +
      `<select class="field" multiple size="4" aria-label="Networks the client mentioned" data-role="i-networks">${nets.map(n => `<option value="${esc(n)}"${v.networks_mentioned.includes(n) ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select>` +
      `<label>Reported elsewhere <select class="field" aria-label="Reported elsewhere" data-role="i-reported">${opts({unknown: 'Unknown', no: 'No', yes: 'Yes'}, v.reported_elsewhere)}</select></label>` +
      Array.from({length: INTAKE_REPORT_ROWS}, (_, i) => reportRow(i)).join('') +
      `<textarea class="field" required minlength="20" maxlength="5000" rows="3" placeholder="Client's account in their own words (no names, phone numbers, e-mails, ID numbers or seed phrases)" aria-label="Client's account" data-role="i-narrative">${esc(v.narrative || '')}</textarea>` +
      (cur ? '<input class="field" required minlength="5" maxlength="1000" placeholder="Why the intake changed" aria-label="Why the intake changed" data-role="i-reason">' : '') +
      `<button type="submit">${cur ? 'Save as V' + esc(cur.version + 1) : 'Save intake V1'}</button></form>`;
    return '<details' + (cur ? ' open' : '') + '><summary>Client intake</summary>' + view +
      `<details${cur ? '' : ' open'}><summary>${cur ? 'Update intake' : 'Record intake'}</summary>${form}</details>` +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="intake-msg"></div></details>`;
  }
  function intakeBody(get, networks, methods, reports) {
    const body = {incident_type: get('i-type'), reported_by: get('i-by'), authority_basis: get('i-auth'), first_contact_channel: get('i-channel'),
      payment_methods: methods, networks_mentioned: networks, reported_elsewhere: get('i-reported'), narrative: get('i-narrative'),
      prior_reports: get('i-reported') === 'yes' ? reports.filter(r => r.body).map(r => {
        const out = {body: r.body}; if (r.reference) out.reference = r.reference; if (r.reported_on) out.reported_on = r.reported_on; return out; }) : []};
    for (const [role, key] of [['i-auth-note', 'authority_note'], ['i-ref', 'client_reference'], ['i-contact', 'first_contact_on'], ['i-first', 'first_payment_on'],
      ['i-last', 'last_payment_on'], ['i-found', 'discovered_on'], ['i-reason', 'change_reason']]) if (get(role)) body[key] = get(role);
    return body;
  }
  async function loadIntake(id, panel) {
    let box = panel.querySelector('[data-role="client-intake"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'client-intake'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = intakeHtml(await api(intakeUrl(id)));
      const f = box.querySelector('[data-role="intake-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => { const el = f.querySelector(`[data-role="${r}"]`); return el ? el.value.trim() : ''; };
        const networks = [...f.querySelector('[data-role="i-networks"]').selectedOptions].map(o => o.value);
        const methods = [...f.querySelectorAll('[data-intake-pay]')].filter(c => c.checked).map(c => c.dataset.intakePay);
        const reports = [...f.querySelectorAll('[data-intake-report]')].map(row => ({body: row.querySelector('[data-role="r-body"]').value,
          reference: row.querySelector('[data-role="r-ref"]').value.trim(), reported_on: row.querySelector('[data-role="r-date"]').value}));
        try { await api(intakeUrl(id), {method: 'POST', body: JSON.stringify(intakeBody(get, networks, methods, reports))}); loadIntake(id, panel); }
        catch (e) { const m = box.querySelector('[data-role="intake-msg"]'); m.className = 'message error'; m.textContent = e.message; }
      };
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.02: case triage. Signals and gaps come from case records; the suggestion is rule-based and only a lead.
  const triageUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/triage';
  const TRIAGE_PRIORITY = {low: 'Low', medium: 'Medium', high: 'High', critical: 'Critical'};
  const TRIAGE_ROUTE = {need_more_information: 'Need more information', preservation_first: 'Preservation first', investigate: 'Investigate',
    refer_to_authority: 'Refer to an authority', monitor_only: 'Monitor only', decline_out_of_scope: 'Decline (out of scope)'};
  const tName = (map, k) => esc(map[k] || k);
  function triageHtml(d) {
    const s = d.signals || {}, sug = d.suggestion || {}, cur = d.current;
    const losses = s.loss_entries || {};
    const pay = s.last_payment_on ? `Last payment ${esc(s.last_payment_on)} (${esc(s.days_since_last_payment)} day(s) ago, from ${esc(String(s.last_payment_source || '').replace(/_/g, ' '))})`
      : 'No payment date on record';
    let html = '<p>' + pay + ` · ${esc(s.linked_wallets || 0)} wallet(s), ${esc(s.linked_transactions || 0)} transaction(s) linked` +
      ` · loss entries: ${esc(losses.confirmed || 0)} confirmed, ${esc(losses.estimated || 0)} estimated, ${esc(losses.unknown || 0)} unknown` +
      ` · ${esc(s.preservation_drafts || 0)} preservation draft(s)</p>`;
    html += (d.gaps || []).length ? '<p><b>Gaps</b></p><ul>' + d.gaps.map(g => `<li data-triage-gap="${esc(g.code)}">${esc(g.text)}</li>`).join('') + '</ul>'
      : '<p>No gaps found in the case records.</p>';
    html += `<p><b>Suggested (rule-based lead)</b>: ${tName(TRIAGE_PRIORITY, sug.priority)} · ${tName(TRIAGE_ROUTE, sug.route)}</p>` +
      '<ul>' + (sug.reasons || []).map(r => `<li>${esc(r)}</li>`).join('') + '</ul>' +
      `<details><summary>Rules</summary><p class="hint">${esc(sug.rules || '')}</p></details>`;
    html += cur ? `<p><b>Decision V${esc(cur.version)}</b>: ${tName(TRIAGE_PRIORITY, cur.priority)} · ${tName(TRIAGE_ROUTE, cur.route)} — ${esc(cur.reason)}` +
      (cur.overrode_suggestion ? ` <span class="badge">differs from suggestion (${tName(TRIAGE_PRIORITY, cur.suggested_priority)} · ${tName(TRIAGE_ROUTE, cur.suggested_route)})</span>` : '') +
      ` <span class="hint">${esc(String(cur.created_at || '').slice(0, 10))} by ${esc(cur.created_by)}</span></p>` : '<p class="hint">No triage decision recorded yet.</p>';
    const older = (d.decisions || []).slice(1);
    if (older.length) html += '<details><summary>Earlier decisions</summary><ul>' + older.map(x =>
      `<li>V${esc(x.version)} · ${tName(TRIAGE_PRIORITY, x.priority)} · ${tName(TRIAGE_ROUTE, x.route)} · ${esc(String(x.created_at || '').slice(0, 10))} by ${esc(x.created_by)}: ${esc(x.reason)}</li>`).join('') + '</ul></details>';
    const pick = cur ? cur.priority : sug.priority, route = cur ? cur.route : sug.route;
    html += '<form data-role="triage-form" style="display:grid;gap:6px;margin-top:6px">' +
      `<select class="field" required aria-label="Priority" data-role="t-priority">${opts(TRIAGE_PRIORITY, pick)}</select>` +
      `<select class="field" required aria-label="First route" data-role="t-route">${opts(TRIAGE_ROUTE, route)}</select>` +
      '<input class="field" required minlength="10" maxlength="1000" placeholder="Why (no names or contact details)" aria-label="Why" data-role="t-reason">' +
      `<label><input type="checkbox" data-role="t-apply" checked> Set the case priority (now ${tName(TRIAGE_PRIORITY, d.case_priority)})</label>` +
      `<button type="submit">Record triage V${esc(cur ? cur.version + 1 : 1)}</button></form>`;
    return '<details open><summary>Case triage</summary>' + html + `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="triage-msg"></div></details>`;
  }
  function triageBody(get, apply) {
    return {priority: get('t-priority'), route: get('t-route'), reason: get('t-reason'), apply_to_case: Boolean(apply)};
  }
  async function loadTriage(id, panel) {
    let box = panel.querySelector('[data-role="case-triage"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'case-triage'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = triageHtml(await api(triageUrl(id)));
      const f = box.querySelector('[data-role="triage-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => f.querySelector(`[data-role="${r}"]`).value.trim();
        try { await api(triageUrl(id), {method: 'POST', body: JSON.stringify(triageBody(get, f.querySelector('[data-role="t-apply"]').checked))}); loadTriage(id, panel); }
        catch (e) { const m = box.querySelector('[data-role="triage-msg"]'); m.className = 'message error'; m.textContent = e.message; }
      };
    } catch (e) { box.innerHTML = ''; }
  }

  // S8.19.12: investigation scope and engagement record, versioned, compared with what the case holds.
  const scopeUrl = id => '/api/v1/cases/' + encodeURIComponent(String(id)) + '/scope';
  const SCOPE_ENG = {victim_recovery_support: 'Victim recovery support', exchange_compliance_review: 'Exchange compliance review',
    law_enforcement_support: 'Law enforcement support', litigation_support: 'Litigation support', internal_review: 'Internal review', other: 'Other'};
  const SCOPE_DEL = {forensic_report: 'Forensic report', loss_schedule: 'Loss schedule', exhibit_register: 'Exhibit register',
    preservation_packets: 'Preservation packets', authority_referral: 'Authority referral', referral_documents: 'Referral documents'};
  const SCOPE_FIELD = {engagement: 'engagement', client_reference: 'client reference', questions: 'questions', networks: 'networks',
    period_from: 'period start', period_to: 'period end', in_scope: 'in scope', out_of_scope: 'out of scope', deliverables: 'deliverables', limitations: 'limitations'};
  const SCOPE_WHY = {network: 'network not in scope', before_period: 'before the scope period', after_period: 'after the scope period'};
  const SCOPE_ACK = {signed_engagement_letter: 'signed engagement letter', email: 'email', meeting: 'meeting', other: 'other'};
  const lines = arr => (arr || []).map(esc).join('\n');
  function scopeHtml(d) {
    const cur = d.current, cov = d.coverage, nets = d.networks_available || [];
    const list = (title, arr) => (arr || []).length ? `<p><b>${title}</b></p><ul style="margin:2px 0 0 18px">${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
    let view = '<p class="hint">No scope recorded yet.</p>';
    if (cur) {
      const ack = cur.acknowledgement;
      view = `<p><b>V${esc(cur.version)}</b> · ${esc(SCOPE_ENG[cur.engagement] || cur.engagement)}${cur.client_reference ? ' · ref ' + esc(cur.client_reference) : ''}` +
        ` · saved ${esc(String(cur.created_at || '').slice(0, 10))} by ${esc(cur.created_by)} · ` +
        (ack ? `client acknowledged ${esc(ack.acknowledged_on)} (${esc(SCOPE_ACK[ack.method] || ack.method)}, recorded by the team)` : '<b>client acknowledgement not recorded</b>') + '</p>' +
        `<p>Networks: ${cur.networks.map(esc).join(', ')} · period ${esc(cur.period_from || 'open')} to ${esc(cur.period_to || 'open')}</p>` +
        list('Questions to answer', cur.questions) + list('In scope', cur.in_scope) + list('Out of scope', cur.out_of_scope) +
        `<p><b>Limitations</b>: ${esc(cur.limitations)}</p>`;
      if (cov) {
        const outL = cov.links_outside_scope || [], outE = cov.losses_outside_scope || [];
        view += '<p><b>Coverage</b>: ' + (cov.within_scope ? 'every linked wallet, transaction and loss entry is inside the scope' : 'items outside the scope need a wider scope or an explanation') +
          (cov.links_without_network ? ` · ${esc(cov.links_without_network)} linked item(s) have no network` : '') + '</p>' +
          (outL.length ? '<ul style="margin:2px 0 0 18px">' + outL.map(l => `<li>${esc(l.kind)} ${esc(l.reference)} on ${esc(l.network)}: network not in scope</li>`).join('') + '</ul>' : '') +
          (outE.length ? '<ul style="margin:2px 0 0 18px">' + outE.map(e => `<li>Loss ${esc(e.occurred_on)} ${esc(e.asset)}${e.network ? ' on ' + esc(e.network) : ''}: ${e.reasons.map(r => esc(SCOPE_WHY[r] || r)).join(', ')}</li>`).join('') + '</ul>' : '') +
          '<p><b>Deliverables</b>: ' + (cov.deliverables || []).map(x => `${esc(SCOPE_DEL[x.deliverable] || x.deliverable)} (${x.status === 'record_present' ? esc(x.records) + ' record(s)' : 'no record yet'})`).join(' · ') + '</p>';
      }
      if ((d.versions || []).length > 1) {
        view += '<details><summary>Earlier versions</summary><ul style="margin:2px 0 0 18px">' + d.versions.slice(1).map(v =>
          `<li>V${esc(v.version)} · ${esc(String(v.created_at || '').slice(0, 10))} by ${esc(v.created_by)}${v.acknowledgement ? ' · acknowledged ' + esc(v.acknowledgement.acknowledged_on) : ''}` +
          `${v.changed && v.changed.length ? ' · changed ' + v.changed.map(c => esc(SCOPE_FIELD[c] || c)).join(', ') : ''}${v.change_reason ? ' · ' + esc(v.change_reason) : ''}</li>`).join('') + '</ul></details>';
      }
      if (cur.version > 1) view += `<p class="hint">V${esc(cur.version)} changed ${cur.changed.map(c => esc(SCOPE_FIELD[c] || c)).join(', ')}: ${esc(cur.change_reason)}</p>`;
    }
    const v = cur || {networks: [], deliverables: []};
    const form = '<form data-role="scope-form" style="display:grid;gap:6px;margin-top:6px">' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap"><select class="field" aria-label="Engagement" data-role="s-eng">' +
      Object.entries(SCOPE_ENG).map(([k, t]) => `<option value="${k}"${v.engagement === k ? ' selected' : ''}>${t}</option>`).join('') + '</select>' +
      `<input class="field" maxlength="120" placeholder="Engagement letter or client reference" aria-label="Client reference" data-role="s-ref" value="${esc(v.client_reference || '')}" style="width:240px">` +
      `<label>From <input class="field" type="date" aria-label="Period start" data-role="s-from" value="${esc(v.period_from || '')}"></label>` +
      `<label>To <input class="field" type="date" aria-label="Period end" data-role="s-to" value="${esc(v.period_to || '')}"></label></div>` +
      `<textarea class="field" required rows="3" placeholder="Questions to answer, one per line" aria-label="Questions to answer" data-role="s-questions">${lines(v.questions)}</textarea>` +
      `<select class="field" multiple required size="5" aria-label="Networks in scope" data-role="s-networks">${nets.map(n => `<option value="${esc(n)}"${v.networks.includes(n) ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select>` +
      `<textarea class="field" rows="2" placeholder="In scope, one per line" aria-label="In scope" data-role="s-in">${lines(v.in_scope)}</textarea>` +
      `<textarea class="field" rows="2" placeholder="Out of scope, one per line" aria-label="Out of scope" data-role="s-out">${lines(v.out_of_scope)}</textarea>` +
      '<fieldset style="display:flex;gap:10px;flex-wrap:wrap"><legend>Deliverables</legend>' + Object.entries(SCOPE_DEL).map(([k, t]) =>
        `<label><input type="checkbox" data-scope-deliverable="${k}"${v.deliverables.includes(k) ? ' checked' : ''}> ${t}</label>`).join('') + '</fieldset>' +
      `<textarea class="field" required minlength="10" maxlength="3000" rows="2" placeholder="Limitations told to the client" aria-label="Limitations" data-role="s-limits">${esc(v.limitations || '')}</textarea>` +
      (cur ? '<input class="field" required minlength="5" maxlength="1000" placeholder="Why the scope changed" aria-label="Why the scope changed" data-role="s-reason">' : '') +
      `<button type="submit">${cur ? 'Save as V' + esc(cur.version + 1) : 'Save scope V1'}</button></form>`;
    const ackForm = cur && !cur.acknowledgement ? `<form data-role="scope-ack-form" data-version="${esc(cur.id)}" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">` +
      '<input class="field" type="date" required aria-label="Client acknowledged on" data-role="k-date">' +
      '<select class="field" aria-label="How acknowledged" data-role="k-method">' + Object.entries(SCOPE_ACK).map(([k, t]) => `<option value="${k}">${t}</option>`).join('') + '</select>' +
      '<input class="field" maxlength="500" placeholder="Note" aria-label="Acknowledgement note" data-role="k-note" style="flex:1;min-width:160px">' +
      `<button type="submit">Record client acknowledgement of V${esc(cur.version)}</button></form>` : '';
    return '<details' + (cur ? ' open' : '') + '><summary>Scope and engagement</summary>' + view + ackForm +
      `<details${cur ? '' : ' open'}><summary>${cur ? 'Change scope' : 'Record scope'}</summary>${form}</details>` +
      `<p class="hint">${esc(d.note || '')}</p><div class="message hidden" data-role="scope-msg"></div></details>`;
  }
  function scopeBody(get, picked, deliverables) {
    const split = s => String(s || '').split('\n').map(x => x.trim()).filter(Boolean);
    const body = {engagement: get('s-eng'), questions: split(get('s-questions')), networks: picked, deliverables, limitations: get('s-limits'),
      in_scope: split(get('s-in')), out_of_scope: split(get('s-out'))};
    if (get('s-ref')) body.client_reference = get('s-ref');
    if (get('s-from')) body.period_from = get('s-from');
    if (get('s-to')) body.period_to = get('s-to');
    if (get('s-reason')) body.change_reason = get('s-reason');
    return body;
  }
  async function loadScope(id, panel) {
    let box = panel.querySelector('[data-role="scope"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'scope'; box.style.marginTop = '12px'; panel.append(box); }
    try {
      box.innerHTML = scopeHtml(await api(scopeUrl(id)));
      const fail = e => { const m = box.querySelector('[data-role="scope-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="scope-form"]');
      f.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => { const el = f.querySelector(`[data-role="${r}"]`); return el ? el.value.trim() : ''; };
        const picked = [...f.querySelector('[data-role="s-networks"]').selectedOptions].map(o => o.value);
        const dels = [...f.querySelectorAll('[data-scope-deliverable]')].filter(c => c.checked).map(c => c.dataset.scopeDeliverable);
        try { await api(scopeUrl(id), {method: 'POST', body: JSON.stringify(scopeBody(get, picked, dels))}); loadScope(id, panel); }
        catch (e) { fail(e); }
      };
      const k = box.querySelector('[data-role="scope-ack-form"]');
      if (k) k.onsubmit = async ev => {
        ev.preventDefault();
        const get = r => k.querySelector(`[data-role="${r}"]`).value.trim();
        const body = {acknowledged_on: get('k-date'), method: get('k-method')};
        if (get('k-note')) body.note = get('k-note');
        try { await api(scopeUrl(id) + '/' + encodeURIComponent(k.dataset.version) + '/acknowledgement', {method: 'POST', body: JSON.stringify(body)}); loadScope(id, panel); }
        catch (e) { fail(e); }
      };
    } catch (e) { box.innerHTML = ''; }
  }

  // S3.20: case-linked pursuit of stolen funds (trace forward, watch where the funds stopped).
  async function loadPursuit(id, panel) {
    let box = panel.querySelector('[data-role="pursuit"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'pursuit'; box.style.marginTop = '12px'; panel.append(box); }
    const u = '/api/v1/cases/' + encodeURIComponent(String(id)) + '/pursuit';
    let d = {destinations: [], alerts: []};
    try { d = await api(u); } catch (e) { box.innerHTML = `<p class="hint">${esc(e.message)}</p>`; return; }
    box.innerHTML = '<details' + (d.destinations.length ? ' open' : '') + '><summary>Pursue stolen funds</summary>' +
      (d.destinations.length ? '<ul style="margin:4px 0 0 18px">' + d.destinations.map(x => `<li><span class="mono">${esc(x.address)}</span> · ${esc(x.reason.replace(/_/g, ' '))} · ${x.watched ? 'monitored' : 'recorded only'}</li>`).join('') + '</ul>' : '') +
      (d.alerts.length ? '<p><b>Activity alerts</b></p><ul style="margin:2px 0 0 18px">' + d.alerts.map(a => `<li>${esc(a.created_at.slice(0, 16))} · ${esc(a.severity)} · ${esc(a.title)} (${esc(a.status)})</li>`).join('') + '</ul>' : '') +
      '<form data-role="pu-form" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px"><input class="field" required pattern="[a-z0-9-]{2,40}" placeholder="Network, e.g. tron" aria-label="Network" data-role="pu-net" style="width:150px">' +
      '<input class="field" required placeholder="Wallet that received the stolen funds" aria-label="Wallet that received the stolen funds" data-role="pu-addr" style="flex:1;min-width:260px">' +
      '<button type="submit">Trace and monitor destinations</button></form><p class="hint">Uses one wallet search. Places where the funds stopped are added to your monitoring watchlist (up to 10) and linked to this case. Leads, not proof.</p>' +
      '<div class="message hidden" data-role="pu-msg"></div></details>';
    const f = box.querySelector('[data-role="pu-form"]');
    f.onsubmit = async ev => {
      ev.preventDefault();
      const m = box.querySelector('[data-role="pu-msg"]'), b = f.querySelector('button');
      b.disabled = true; m.className = 'message info'; m.textContent = 'Tracing…';
      try {
        const r = await api(u, {method: 'POST', body: JSON.stringify({network: f.querySelector('[data-role="pu-net"]').value.trim(), address: f.querySelector('[data-role="pu-addr"]').value.trim()})});
        await loadPursuit(id, panel);
        const m2 = box.querySelector('[data-role="pu-msg"]');
        m2.className = 'message success'; m2.textContent = `${r.destinations.filter(x => x.watched).length} destination(s) now monitored, ${r.destinations.filter(x => !x.watched).length} recorded. ${r.note}`;
      } catch (e) { m.className = 'message error'; m.textContent = e.message; b.disabled = false; }
    };
  }

  // S10.7: entity resolution workbench  // S10.7: entity resolution workbench (possible links recorded and reviewed by people).
  const TYPES = ['wallet', 'domain', 'company', 'email', 'username', 'phone', 'website'];
  async function loadEntities(id, panel) {
    let box = panel.querySelector('[data-role="entities"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'entities'; box.style.marginTop = '12px'; panel.append(box); }
    const url = '/api/v1/cases/' + encodeURIComponent(String(id)) + '/entity-links';
    try {
      const d = await api(url);
      const sel = r => `<select class="field" data-role="${r}" aria-label="Identifier type">${TYPES.map(t => `<option>${t}</option>`).join('')}</select>`;
      box.innerHTML = '<h3 style="margin:0 0 4px">Possible entity links</h3>' + ((d.items || []).length ? '<ul style="margin:2px 0 0 18px">' + d.items.map(l =>
        `<li>${esc(l.a_type)} <b>${esc(l.a_value)}</b> ↔ ${esc(l.b_type)} <b>${esc(l.b_value)}</b> · ${esc(l.status)} (${esc(l.confidence)})` +
        `<br><span class="hint">Basis: ${esc(l.basis)}${l.reason ? ' · ' + esc(l.reason) : ''}</span> ` +
        ['supported', 'rejected'].filter(s => s !== l.status).map(s => `<button class="secondary" type="button" data-el="${esc(l.link_id)}" data-el-status="${s}">Mark ${s}</button>`).join(' ') + '</li>').join('') + '</ul>'
        : '<p class="hint">No links recorded.</p>') + `<p class="hint">${esc(d.note)}</p>` +
        '<form data-role="el-form" style="display:flex;gap:6px;flex-wrap:wrap">' + sel('el-at') + '<input class="field" required placeholder="Identifier" aria-label="First identifier" data-role="el-a">' +
        sel('el-bt') + '<input class="field" required placeholder="Identifier" aria-label="Second identifier" data-role="el-b">' +
        '<input class="field" required minlength="5" placeholder="Basis: source URL or evidence" aria-label="Basis" data-role="el-basis" style="min-width:240px">' +
        '<select class="field" data-role="el-conf" aria-label="Confidence"><option>low</option><option selected>medium</option><option>high</option></select><button type="submit">Record possible link</button></form>' +
        '<div class="message hidden" data-role="el-msg"></div>';
      const fail = e => { const m = box.querySelector('[data-role="el-msg"]'); m.className = 'message error'; m.textContent = e.message; };
      const f = box.querySelector('[data-role="el-form"]'), v = r => f.querySelector(`[data-role="${r}"]`).value.trim();
      f.onsubmit = async ev => { ev.preventDefault();
        try { await api(url, {method: 'POST', body: JSON.stringify({a: {type: v('el-at'), value: v('el-a')}, b: {type: v('el-bt'), value: v('el-b')}, basis: v('el-basis'), confidence: v('el-conf')})}); loadEntities(id, panel); }
        catch (e) { fail(e); } };
      box.querySelectorAll('[data-el]').forEach(b => b.addEventListener('click', async () => {
        const reason = (prompt('Reason for marking this link ' + b.dataset.elStatus + ':') || '').trim();
        if (reason.length < 5) return;
        try { await api(url + '/' + encodeURIComponent(b.dataset.el) + '/review', {method: 'POST', body: JSON.stringify({status: b.dataset.elStatus, reason})}); loadEntities(id, panel); }
        catch (e) { fail(e); }
      }));
    } catch (e) { box.innerHTML = ''; }
  }

  // S9.14: fixed quality checklist before sharing a report.
  function qualityHtml(d) {
    const mark = {pass: 'OK', warn: 'Check', fail: 'Fix'};
    return `<h3 style="margin:0 0 4px">Report quality review · ${esc(mark[d.overall] || d.overall)}</h3><ul style="margin:2px 0 0 18px">` +
      (d.checks || []).map(c => `<li><b>${esc(mark[c.status] || c.status)}</b> ${esc(c.finding)}${c.next_action ? ' <span class="hint">→ ' + esc(c.next_action) + '</span>' : ''}</li>`).join('') +
      `</ul><p class="hint">${esc(d.note || '')}</p>`;
  }
  async function loadQuality(id, panel) {
    let box = panel.querySelector('[data-role="quality"]');
    if (!box) { box = document.createElement('div'); box.dataset.role = 'quality'; box.style.marginTop = '12px'; panel.prepend(box); }
    try {
      box.innerHTML = qualityHtml(await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/quality-review')) +
        // S8.13: evidence dependency graph (recorded links only)
        `<p><a class="link" href="/api/v1/cases/${encodeURIComponent(String(id))}/evidence-graph?format=graphml" download>Download evidence dependency graph (GraphML)</a></p>`;
      // S9.10: rule-based next steps (read-only suggestions).
      const cp = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/copilot-plan');
      if ((cp.steps || []).length) box.innerHTML = '<h3 style="margin:0 0 4px">Suggested next steps</h3><ol style="margin:2px 0 6px 18px">' +
        cp.steps.map(st => `<li>${esc(st.step)} <span class="hint">· ${esc(st.tool)}</span></li>`).join('') + `</ol><p class="hint">${esc(cp.note)}</p>` + box.innerHTML;
      // S9.11: four fixed perspectives on the same evidence.
      const mr = await api('/api/v1/cases/' + encodeURIComponent(String(id)) + '/multi-review');
      box.innerHTML += '<h3 style="margin:8px 0 4px">Evidence review by perspective</h3>' + ['forensic', 'risk', 'threat', 'contradiction'].map(k =>
        `<details${(mr[k] || []).some(f => f.severity !== 'info') ? ' open' : ''}><summary>${esc(k[0].toUpperCase() + k.slice(1))}</summary><ul style="margin:2px 0 4px 18px">` +
        (mr[k] || []).map(f => `<li>${f.severity !== 'info' ? '<b>' + esc(f.severity) + '</b> ' : ''}${esc(f.finding)} <span class="hint">(${esc(f.source)})</span></li>`).join('') +
        `</ul><p class="hint">${esc((mr.limits || {})[k] || '')}</p></details>`).join('');
    } catch (e) { box.innerHTML = ''; }
  }

  function install() {
    ensurePanel();
    document.addEventListener('amlpro:workspace-ready', loadMyClientCases);
    document.addEventListener('amlpro:workspace-hidden', () => document.getElementById('clientCasesCard')?.remove());
    const currentOpen = globalThis.openCase;
    if (typeof currentOpen === 'function' && !currentOpen.__s112MembersWrapped) {
      const wrapped = async function (id, ...args) {
        const result = await currentOpen.call(this, id, ...args);
        await load(id || (typeof selectedCaseId !== 'undefined' ? selectedCaseId : ''));
        return result;
      };
      wrapped.__s112MembersWrapped = true;
      wrapped.__s88DecisionWrapped = currentOpen.__s88DecisionWrapped;
      globalThis.openCase = wrapped;
    }
  }
  globalThis.caseMembersUi = {queueHtml, url, rows, linksUrl, linkRows, clientHtml, hypHtml, taskHtml, timeHtml, lossHtml, lossBody, lossVerificationHtml, receiptHtml, receiptCandidatesHtml, receiptPrefill, recoveryHtml, recoveryBody, exhibitHtml, exhibitBody, preservationHtml, preservationBody, packetFileName, authorityHtml, authorityBody, authorityUpdateBody, counselHtml, counselBody, counselUpdateBody, intakeHtml, intakeBody, triageHtml, triageBody, scopeHtml, scopeBody, referralDocHtml, referralDocBody, referralDocFileName, qualityHtml, exportsHtml, redactionText, redactedCopyText};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, {once: true});
    else install();
  }
})();
