// AMLPro S9.14.07, S10.15.08: which checks are done, missing or out of date per customer, and two to five customers side by side.
'use strict';
(function () {
  const e = s => escapeHtml(s), day = t => t ? e(String(t).slice(0, 10)) : '';
  const STATE = {done: ['', 'Done'], missing: ['b-bad', 'Missing'], out_of_date: ['b-warn', 'Out of date'], open: ['b-warn', 'Open']};
  const state = c => { const [cls, text] = STATE[c.state] || ['b-bad', 'Unknown']; return `<span class="badge ${cls}">${text}</span>`; };
  // Never green: a missing check must not sit beside a comforting result.
  const result = i => !i.result ? '<b>Nothing checked</b>' : `<b>${e(i.result)}</b>` + (i.result_complete ? '' : '<br><span class="hint">Checks are not complete</span>');
  const grid = (head, rows) => `<div class="tablewrap"><table><thead><tr>${head.map(h => `<th scope="col" style="text-transform:none">${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr><th scope="row" style="text-transform:none">${r[0]}</th>${r.slice(1).map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;

  globalThis.customerChecksHtml = function (d, chosen) {
    if (!d.items.length) return '<p>No customer yet.</p>';
    return grid(['Customer', 'Not done', 'Done', 'Compare'], d.items.map(i => [`${e(i.customer.name)}<br><span class="hint">${e(i.customer.reference || i.customer.id)}</span>`,
      i.not_done.map(k => `${state(i.checks[k])} ${e(d.check_names[k])}<br><span class="hint">${e(i.checks[k].detail)}</span>`).join('<br>') || 'Nothing open',
      e(Object.keys(d.check_names).filter(k => i.checks[k].state === 'done').map(k => d.check_names[k]).join(', ') || 'None'),
      `<input type="checkbox" data-cc-pick="${e(i.customer.id)}" aria-label="Compare ${e(i.customer.name)}"${chosen.has(i.customer.id) ? ' checked' : ''}>`])) +
      (d.partial ? '<p class="hint"><b>Only the first 100 customers by name are listed.</b></p>' : '') + `<p class="hint">${e(d.note)}</p>`;
  };
  globalThis.customerCompareHtml = function (d) {
    const all = f => d.items.map(f), F = i => i.facts;
    const rows = [['Most serious saved result', ...all(result)], ...Object.keys(d.check_names).map(k => [e(d.check_names[k]), ...all(i => `${state(i.checks[k])}<br><span class="hint">${e(i.checks[k].detail)}${i.checks[k].at ? ' · ' + day(i.checks[k].at) : ''}</span>`)]),
      ['Networks', ...all(i => e(F(i).networks.join(', ')) || 'None recorded')], ['Reasons behind the result', ...all(i => F(i).reasons.map(e).join('<br>') || 'None saved')],
      ['Transfers that asked for a review', ...all(i => e(F(i).transfers_with_review))], ['Decisions', ...all(i => { const x = F(i).decisions; return `${e(x.total)} recorded, ${e(x.rejected)} rejected, ${e(x.open)} on hold or escalated`; })],
      ['Policy', ...all(i => `Screen again after ${e(F(i).policy.rescreen_days)} days, hold from ${e(F(i).policy.hold_from)}`)]];
    return `<h3>Side by side</h3>${grid(['', ...d.items.map(i => e(i.customer.name))], rows)}<p class="hint">In the order that you chose. No ranking. ${e(d.note)}</p>`;
  };

  document.addEventListener('DOMContentLoaded', () => {
    const page = document.querySelector('.page[data-page="customers"]');
    if (!page) return;
    page.insertAdjacentHTML('beforeend', '<div class="card mt" id="dcCard"><div class="sectionhead"><div><h2>Due-diligence checks</h2><small>What is missing for each customer or business counterparty</small></div><button class="btn secondary" type="button" id="dcLoad">Show checks</button></div>' +
      '<div id="dcList"></div><div class="formrow mt hidden" id="dcBar"><button class="btn" type="button" id="dcCompare">Compare the chosen</button><span class="hint">Choose two to five.</span></div><div id="dcOut" aria-live="polite"></div></div>');
    const chosen = new Set();
    const into = async (box, path, html) => {
      try { const d = await api('/api/v1/customers/' + path); $(box).innerHTML = html(d); return d; }
      catch (err) { $(box).innerHTML = `<div class="message error">This part could not be loaded, so do not read it as empty. ${e(err.message)}</div>`; return null; }
    };
    $('dcLoad').addEventListener('click', async () => {
      $('dcLoad').disabled = true; $('dcOut').innerHTML = '';
      const d = await into('dcList', 'checks', x => { const ids = new Set(x.items.map(i => i.customer.id)); chosen.forEach(c => { if (!ids.has(c)) chosen.delete(c); }); return globalThis.customerChecksHtml(x, chosen); });
      $('dcBar').classList.toggle('hidden', !d || d.items.length < 2); $('dcLoad').disabled = false;
    });
    $('dcList').addEventListener('change', ev => {
      const id = ev.target.dataset.ccPick;
      if (!id) return;
      if (ev.target.checked && chosen.size >= 5) { ev.target.checked = false; notify('Choose at most five customers.', 'error'); return; }
      if (ev.target.checked) chosen.add(id); else chosen.delete(id);
    });
    $('dcCompare').addEventListener('click', () => {
      if (chosen.size < 2) { notify('Choose at least two customers.', 'error'); return; }
      into('dcOut', 'compare?' + [...chosen].map(c => 'id=' + encodeURIComponent(c)).join('&'), globalThis.customerCompareHtml);
    });
  });
})();
