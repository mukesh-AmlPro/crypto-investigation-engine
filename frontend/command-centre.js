// AMLPro S12.21.10: one entry point for the Super Admin. S1.18.02 seats and S1.18.04 plan changes. No payment anywhere.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const value = v => v === null || v === undefined || v === '' ? 'none' : /^\d{4}-\d\d-\d\dT/.test(String(v)) ? fmtTime(v) : typeof v === 'number' ? v.toLocaleString('en-US') : v;
  globalThis.commandCentreHtml = d => `<p>${d.attention_count ? `<b>${e(d.attention_count)} ${d.attention_count === 1 ? 'point needs' : 'points need'} attention.</b>` : 'No point needs attention in the parts below.'}</p>` +
    `<div style="display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr))">${d.areas.map(a => `<section class="card" aria-label="${e(a.title)}"><h3 style="margin-top:0">${e(a.title)}</h3>` +
      (a.available ? `<dl style="margin:0">${a.figures.map(f => `<div class="formrow" style="justify-content:space-between"><dt class="hint">${e(f.name)}</dt><dd style="margin:0"><b>${e(value(f.value))}</b></dd></div>`).join('')}</dl>` : '') +
      a.attention.map(x => `<p style="margin:8px 0 0"><span class="badge ${a.available ? 'b-warn' : 'b-bad'}">${a.available ? 'Check' : 'Unknown'}</span> ${e(x)}</p>`).join('') +
      `<div class="formrow mt">${a.links.map(l => `<a class="btn secondary sm" href="#${e(l.page)}" data-ccmd="${e(l.element)}" aria-label="${e(l.label)}: ${e(a.title)}">${e(l.label)}</a>`).join('')}</div></section>`).join('')}</div><p class="hint">${e(d.note)}</p>`;
  globalThis.seatsHtml = s => `<p>${s.seats == null ? `No limit. ${e(s.used)} active investigator${s.used === 1 ? '' : 's'}.` : `<b>${e(s.used)} of ${e(s.seats)}</b> seats in use, ${e(s.free)} free.`}</p>` +
    (s.over ? `<div class="message error">${e(s.used - s.seats)} more active than seats. Nobody was switched off. No account can be added until the number fits.</div>` : '') +
    `<form id="ccSeatForm" class="formrow"><input class="field" type="number" min="1" max="100000" step="1" id="ccSeatMax" value="${e(s.seats ?? '')}" placeholder="No limit" aria-label="Number of seats"><button class="btn secondary" type="submit">Save seats</button></form>` +
    (s.history.length ? `<details class="mt"><summary>History</summary><div class="tablewrap">${table(['When', 'Seats', 'By'], s.history.map(h => [e(fmtTime(h.set_at)), h.seats == null ? 'no limit' : e(h.seats), e(h.set_by)]))}</div></details>` : '') + `<p class="hint">${e(s.note)}</p>`;
  globalThis.planChangeText = c => {
    if (c.change === 'none') return `${c.email} already has the ${c.to.toUpperCase()} plan.`;
    const line = (name, u) => `${name}: ${u.used} used, ${u.left_after} left this month after the change (limit ${u.limit_after})` + (u.running ? `, ${u.running} running now` : '');
    return `${c.change === 'upgrade' ? 'Upgrade' : 'Downgrade'} ${c.email} from ${c.from.toUpperCase()} to ${c.to.toUpperCase()}: not saved yet.\n\n${line('Wallet searches', c.usage.wallet_searches)}\n${line('Transaction searches', c.usage.transaction_searches)}\n` +
      `Downloads: ${c.downloads_after ? 'allowed' : 'stopped at once'}\n\n${c.what_happens.limits}\n${c.what_happens.running}\n${c.what_happens.kept}\n` + (c.history.length ? `\nLast change: ${String(c.history[0].at).slice(0, 10)}, ${c.history[0].from} to ${c.history[0].to}` : '\nNo earlier change is recorded.');
  };
  globalThis.planHistoryHtml = d => `<details class="mt"><summary>Changes of my plan</summary>` + (d.items.length ? `<div class="tablewrap">${table(['When', 'From', 'To'], d.items.map(i => [e(fmtTime(i.at)), e(i.from), e(i.to)]))}</div>` : '<p>No change is recorded.</p>') +
    `<ul class="hint">${Object.values(d.what_happens).map(x => `<li>${e(x)}</li>`).join('')}</ul></details>`;

  const bad = err => `<div class="message error">This part could not be loaded, so its state is unknown. ${e(err.message)}</div>`;
  globalThis.loadCommandCentre = async () => {
    if (!$('ccmdOut')) return;
    try { const d = await api('/api/v1/admin/command-centre'); $('ccmdOut').innerHTML = globalThis.commandCentreHtml(d); $('ccmdWhen').textContent = 'Read ' + fmtTime(d.generated_at); }
    catch (err) { $('ccmdOut').innerHTML = bad(err); }
  };
  globalThis.loadSeats = async () => {
    if (!$('ccSeats')) return;
    try { $('ccSeats').innerHTML = globalThis.seatsHtml(await api('/api/v1/admin/seats')); } catch (err) { $('ccSeats').innerHTML = bad(err); }
  };
  document.addEventListener('DOMContentLoaded', () => {
    if (!$('ccmdOut')) return;
    $('ccRefresh').addEventListener('click', () => { globalThis.loadCommandCentre(); globalThis.loadSeats(); });
    $('ccmdOut').addEventListener('click', ev => {
      const a = ev.target.closest('[data-ccmd]');
      if (a && a.dataset.ccmd) setTimeout(() => { const el = $(a.dataset.ccmd); if (el) (el.closest('.card') || el).scrollIntoView({block: 'start'}); }, 60);
    });
    $('ccPlans').addEventListener('change', async ev => {   // what the choice would mean, before it is saved
      const id = ev.target.dataset.userPlan;
      if (!id) return;
      try { $('ccPlanChange').innerHTML = `<div class="notice" style="white-space:pre-line">${e(globalThis.planChangeText(await api(`/api/v1/admin/entitlements/users/${encodeURIComponent(id)}/change?plan=${encodeURIComponent(ev.target.value)}`)))}</div>`; }
      catch (err) { $('ccPlanChange').innerHTML = bad(err); }
    });
    $('ccPlans').addEventListener('click', ev => { if (ev.target.closest('[data-user-plan-save]')) $('ccPlanChange').innerHTML = ''; });
    $('ccSeats').addEventListener('submit', async ev => {
      if (ev.target.id !== 'ccSeatForm') return;
      ev.preventDefault();
      const v = $('ccSeatMax').value.trim();
      try { await api('/api/v1/admin/seats', {method: 'PUT', body: JSON.stringify({seats: v ? Number(v) : null})}); notify(v ? 'Seats saved.' : 'Seat limit removed.', 'success'); globalThis.loadSeats(); globalThis.loadCommandCentre(); }
      catch (err) { notify(err.message, 'error'); }
    });
    const page = document.querySelector('.page[data-page="accountSecurity"]');
    if (page) page.insertAdjacentHTML('beforeend', '<div class="card mt"><h2>My plan</h2><div id="planHistory"></div></div>');
    const mine = async () => {
      if (!signedInUser || (location.hash || '').slice(1) !== 'accountSecurity' || !$('planHistory')) return;
      try { $('planHistory').innerHTML = globalThis.planHistoryHtml(await api('/api/v1/entitlements/me/history')); } catch (err) { $('planHistory').innerHTML = bad(err); }
    };
    window.addEventListener('hashchange', mine);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); mine(); } }, 500);
  });
})();
