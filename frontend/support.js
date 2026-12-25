// AMLPro S11.9.02: questions to the Super Admin with their status and answers. No e-mail is sent.
'use strict';
(function () {
  const e = s => escapeHtml(s), when = t => e(fmtTime(t));
  const STATUS = {waiting: 'waiting for an answer', answered: 'answered', closed: 'closed'};
  const WARNING = '<div class="message error"><b>Never send a recovery phrase, private key, password or code.</b> AMLPro never asks for them.</div>';
  globalThis.supportListHtml = function (items, admin) {
    if (!items.length) return admin ? '<p>No open request.</p>' : '<p>You have not sent a request yet.</p>';
    return items.map(r => `<details data-sup="${e(r.id)}"><summary><b>${e(r.subject)}</b> · ${e(r.topic_name)} · ${e(STATUS[r.status] || r.status)}${admin ? ' · ' + e(r.from) : ''} · ${when(r.updated_at)}</summary>` +
      r.messages.map(m => `<div class="mt"><b>${m.by === 'support' ? 'Support' : m.by === 'you' ? 'You' : e(m.by)}</b> <span class="hint">${when(m.at)}</span><p style="white-space:pre-wrap;overflow-wrap:anywhere;margin:2px 0">${e(m.body)}</p></div>`).join('') +
      (r.status === 'closed' ? '<p class="hint">Closed. Send a new request if you need more.</p>' : `<div class="formrow mt"><textarea class="field" rows="2" maxlength="4000" data-sup-body aria-label="${admin ? 'Answer' : 'Add to this request'}" style="flex:1;min-width:220px"></textarea>` +
        `<button class="btn secondary" type="button" data-sup-do="${admin ? 'answer' : 'messages'}">${admin ? 'Answer' : 'Send'}</button>${admin ? '<button class="btn secondary" type="button" data-sup-do="close">Close</button>' : ''}</div>`) + `<p class="hint">${e(r.id)}</p></details>`).join('');
  };

  function wire(box, base, admin, load, say) {
    $(box).addEventListener('click', async ev => {
      const b = ev.target.closest('[data-sup-do]');
      if (!b) return;
      const row = b.closest('[data-sup]'), id = row.dataset.sup, act = b.dataset.supDo, text = row.querySelector('[data-sup-body]').value;
      b.disabled = true;
      try { await api(`${base}/${encodeURIComponent(id)}/${act}`, {method: 'POST', ...(act === 'close' ? {} : {body: JSON.stringify({body: text})})}); await load(id); say(act === 'close' ? 'Closed.' : 'Sent.', 'success'); }
      catch (err) { b.disabled = false; say(err.message, 'error'); }
    });
  }
  const reopen = (box, id) => { const d = id && Array.from($(box).querySelectorAll('[data-sup]')).find(x => x.dataset.sup === id); if (d) d.open = true; };

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="accountSecurity"]'), control = document.querySelector('.page[data-page="control"]');
    if (page) {
      page.insertAdjacentHTML('beforeend', `<div class="card mt" id="supportCard"><div class="sectionhead"><div><h2>Help and problems</h2><small>Ask your Super Admin and read the answer here. No e-mail is sent.</small></div></div>${WARNING}` +
        '<form id="supForm" class="grid" style="gap:8px"><div class="formrow"><select class="field" id="supTopic" aria-label="Topic"></select><input class="field" id="supSubject" required minlength="3" maxlength="160" placeholder="Subject" aria-label="Subject" style="flex:1;min-width:200px"></div>' +
        '<textarea class="field" id="supBody" rows="4" required minlength="3" maxlength="4000" placeholder="What do you need, or what went wrong?" aria-label="Your question or problem"></textarea><div class="formrow"><button class="btn" type="submit">Send</button></div></form><div id="supMsg" class="message hidden" role="status"></div><div id="supList" class="mt"></div></div>');
      const say = (t, k) => msg($('supMsg'), t, k);
      const load = async id => {
        try {
          const d = await api('/api/v1/support');
          if (!$('supTopic').options.length) $('supTopic').innerHTML = Object.entries(d.topics).map(([k, v]) => `<option value="${e(k)}">${e(v)}</option>`).join('');
          $('supList').innerHTML = globalThis.supportListHtml(d.items, false); reopen('supList', id);
        } catch (err) { $('supList').innerHTML = `<div class="message error">Your requests could not be loaded. ${e(err.message)}</div>`; }
      };
      wire('supList', '/api/v1/support', false, load, say);
      $('supForm').addEventListener('submit', async ev => {
        ev.preventDefault();
        const b = $('supForm').querySelector('[type="submit"]');
        b.disabled = true;
        try { const r = await api('/api/v1/support', {method: 'POST', body: JSON.stringify({topic: $('supTopic').value, subject: $('supSubject').value, body: $('supBody').value})}); $('supSubject').value = ''; $('supBody').value = ''; await load(r.id); say('Sent. The answer will appear here.', 'success'); }
        catch (err) { say(err.message, 'error'); } finally { b.disabled = false; }
      });
      const show = () => { if ((location.hash || '').slice(1) === 'accountSecurity' && signedInUser) load(); };
      window.addEventListener('hashchange', show);
      const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); show(); } }, 500);
    }
    if (control) {
      control.insertAdjacentHTML('beforeend', '<div class="card mt"><div class="sectionhead"><div><h2>Support requests</h2><small>From your organisation; who waits longest comes first</small></div><select class="field" id="suaStatus" aria-label="Requests to show"><option value="open">Open</option><option value="closed">Closed</option></select></div><div id="suaMsg" class="message hidden" role="status"></div><div id="suaList"></div></div>');
      const say = (t, k) => msg($('suaMsg'), t, k);
      const load = async id => {
        try { const d = await api('/api/v1/admin/support?status=' + encodeURIComponent($('suaStatus').value)); $('suaList').innerHTML = globalThis.supportListHtml(d.items, true) + (d.partial ? '<p class="hint"><b>Only 200 are listed.</b></p>' : ''); reopen('suaList', id); }
        catch (err) { $('suaList').innerHTML = `<div class="message error">The requests could not be loaded. ${e(err.message)}</div>`; }
      };
      wire('suaList', '/api/v1/admin/support', true, load, say);
      $('suaStatus').addEventListener('change', () => load());
      const show = () => { if ((location.hash || '').slice(1) === 'control' && signedInUser && signedInUser.role === 'super_admin') load(); };
      window.addEventListener('hashchange', show);
      const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); show(); } }, 500);
    }
  });
})();
