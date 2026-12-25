// AMLPro S3.18: how the addresses of a saved graph are connected, also over time. Shown inside the saved investigation.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const table = (heads, rows) => `<div class="tablewrap"><table><thead><tr>${heads.map(h => `<th scope="col">${e(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const who = n => `${n.label ? e(n.label) + '<br>' : ''}${n.network ? addrLink(n.network, n.address, n.address) : `<span class="mono">${e(n.address)}</span>`}`;
  const between = v => v == null ? 'not calculated' : e(v);
  const day = v => e(fmtTime(v));

  function html(d) {
    return `<h3>Connections in this saved graph</h3><p>${e(d.addresses)} addresses and ${e(d.transfers)} transfers.</p>` + (d.missing.length ? `<div class="notice">${d.missing.map(e).join('<br>')}</div>` : '') +
      '<h4>Most connected</h4>' + table(['Address', 'Betweenness', 'Paid by', 'Paid to', 'Transfers'], d.central.map(n => [who(n), between(n.betweenness), e(n.paid_by), e(n.paid_to), e(n.transfers)])) +
      (d.windows.length ? '<h4>Over time</h4>' + table(['Time', 'Addresses', 'Transfers', 'Highest in this time (betweenness; paid by / paid to)'], d.windows.map(w => [`${day(w.from)} to ${day(w.to)}`, e(w.addresses), e(w.transfers),
        w.top.map(n => `${who(n)} <small class="hint">${between(n.betweenness)}; ${e(n.paid_by)} / ${e(n.paid_to)}</small>`).join('<br>') || 'no transfers'])) : '') +
      `<h4>Groups that trade mostly among themselves</h4><p class="hint">Modularity: ${d.modularity == null ? 'unknown' : e(d.modularity)}. ${e(d.methods.modularity)}</p>` +
      (d.communities.length ? d.communities.map((g, i) => `<details><summary style="min-height:24px">Group ${i + 1}: ${e(g.size)} addresses</summary><ul>${g.members.map(m => `<li style="overflow-wrap:anywhere">${who(m)}</li>`).join('')}</ul>${g.members_omitted ? `<p class="hint">${e(g.members_omitted)} more are not shown.</p>` : ''}</details>`).join('') +
        (d.communities_total > d.communities.length ? `<p class="hint">${e(d.communities_total - d.communities.length)} smaller groups are not shown.</p>` : '') : '<p class="hint">No group of two or more, or not calculated.</p>') +
      `<h4>How this is calculated</h4>${['degree', 'betweenness', 'communities'].map(k => `<p class="hint">${e(k[0].toUpperCase() + k.slice(1))}: ${e(d.methods[k])}</p>`).join('')}${d.limits.map(x => `<p class="hint">${e(x)}</p>`).join('')}<p class="hint">Saved graph ${e(d.investigation_id)}, ${day(d.saved_at)}.</p>`;
  }

  document.addEventListener('DOMContentLoaded', () => {
    const detail = $('invDetail');
    if (!detail) return;
    detail.addEventListener('click', async event => {
      const b = event.target.closest('[data-inv-analytics]');
      if (!b) return;
      let out = document.getElementById('invAnalytics');
      if (!out) { detail.insertAdjacentHTML('beforeend', '<div id="invAnalytics" class="mt" role="status" aria-live="polite"></div>'); out = document.getElementById('invAnalytics'); }
      b.disabled = true; out.innerHTML = '<div class="message">Calculating…</div>';
      try { out.innerHTML = `<div class="message" style="overflow-wrap:anywhere">${html(await api(`/api/v1/workspace/investigations/${encodeURIComponent(b.dataset.invAnalytics)}/analytics`))}</div>`; }
      catch (err) { out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { b.disabled = false; }
    });
  });
  globalThis.graphAnalyticsUi = {html};
})();
