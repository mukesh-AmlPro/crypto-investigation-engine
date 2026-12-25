// AMLPro S10.10: what the stored records link to one wallet, transaction, website or organisation. The table is the full answer; the picture repeats it.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  const link = (url, text) => /^https?:\/\//.test(String(url || '')) ? `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(text)}</a>` : e(text);
  const none = '<span class="hint">not recorded</span>', cut = s => (s = String(s)).length > 30 ? s.slice(0, 17) + '…' + s.slice(-10) : s;
  const STATE = {current: '', expired: 'expired, counts for nothing', removed: 'removed from the list'};
  function picture(d) {
    const kids = new Map(), at = new Map([['subject', [16, 0]]]), rows = [];
    for (const l of d.links) if (!at.has(l.to)) { at.set(l.to, null); kids.set(l.from, [...(kids.get(l.from) || []), l.to]); }
    const place = (id, depth) => { for (const k of kids.get(id) || []) { rows.push(k); at.set(k, [16 + depth * 210, 30 + rows.length * 26]); place(k, depth + 1); } };
    place('subject', 1);
    if (rows.length < 2) return '';
    at.set('subject', [16, 30]);
    const by = Object.fromEntries(d.nodes.map(n => [n.id, n])), h = 50 + rows.length * 26;
    const lines = d.links.filter(l => at.get(l.from) && at.get(l.to)).map(l => { const [x, y] = at.get(l.from), [u, v] = at.get(l.to); return `<path d="M${x + 6} ${y + 4}V${v - 4}H${u - 6}" fill="none" stroke="currentColor" stroke-opacity=".4"${l.state === 'current' ? '' : ' stroke-dasharray="4 4"'}></path>`; }).join('');
    return `<details class="mt"><summary>Picture of the links</summary><div class="tablewrap"><svg viewBox="0 0 720 ${h}" width="720" height="${h}" role="img" aria-label="The subject and ${rows.length} linked records; the table lists the same" font-size="12" fill="currentColor">${lines}` +
      ['subject', ...rows].map(id => { const [x, y] = at.get(id); return `<text x="${x}" y="${y}"${id === 'subject' ? ' font-weight="700"' : ''}>${e(by[id].kind)}: ${e(cut(by[id].name))}</text>`; }).join('') + '</svg></div><p class="hint">A dashed line is an expired label or a removed listing.</p></details>';
  }
  function graphHtml(d) {
    const by = Object.fromEntries(d.nodes.map(n => [n.id, n])), about = n => `${e(n.kind)}<br><b style="overflow-wrap:anywhere">${e(n.name)}</b>${n.network ? `<br><span class="hint">${e(n.network)}</span>` : ''}`;
    const facts = f => [f.label && `label "${f.label}"`, f.own_workspace && 'added in your workspace', f.programmes && f.programmes.length && `programmes ${f.programmes.join(', ')}`, f.removed_in && `removed in ${f.removed_in}`, f.wallets_in_all_lists && `${f.wallets_in_all_lists} wallets in all lists`].filter(Boolean);
    const can = n => ['wallet', 'transaction', 'website', 'organisation'].includes(n.kind);
    return `<p><b>${e(d.links.length)} ${d.links.length === 1 ? 'link' : 'links'}</b> for ${e(d.subject.kind)} <span class="mono" style="overflow-wrap:anywhere">${e(d.subject.name)}</span>${d.expired ? `, ${e(d.expired)} of them expired or removed` : ''}.</p>` +
      d.conflicts.map(c => `<div class="notice"><b>Does not fit together:</b> ${e(c.text)}</div>`).join('') +
      (d.links.length ? `<div class="tablewrap">${table(['From', 'Link', 'To', 'Source and date', 'Confidence', 'Expiry'], d.links.map(l => [about(by[l.from]), e(l.relation) + (facts(l.facts).length ? `<br><span class="hint">${e(facts(l.facts).join('; '))}</span>` : ''), about(by[l.to]) + (can(by[l.to]) ? `<br><button class="link" type="button" data-kg-kind="${e(by[l.to].kind)}" data-kg-net="${e(by[l.to].network || '')}" data-kg-ref="${e(by[l.to].name)}">Show its links</button>` : ''),
        `${link(l.source_url, l.source)}<br><span class="hint">${l.date ? `${e(l.date_means)} ${e(l.date)}` : 'date not recorded'}</span>`, (l.confidence ? e(l.confidence) : none) + (l.basis ? `<br><span class="hint">${e(l.basis)}</span>` : ''), (l.expires ? e(fmtTime(l.expires)) : none) + (STATE[l.state] ? `<br><b>${e(STATE[l.state])}</b>` : '')]))}</div>` : '<p>These records hold no link.</p>') +
      (d.links_left_out ? `<p class="hint">${e(d.links_left_out)} more links are not shown.</p>` : '') + picture(d) + `<p class="hint">${e(d.note)}</p>`;
  }
  globalThis.knowledgeGraphUi = {graphHtml};

  document.addEventListener('DOMContentLoaded', () => {
    const after = $('edCard') || $('epCard');
    if (!after) return;
    after.insertAdjacentHTML('afterend', '<div class="card mt" id="kgCard"><div class="sectionhead"><div><h2>Links in our records</h2><small>Labels, sanctions lists, reviewed reports, documented incidents and bundled lists. Nothing is looked up elsewhere.</small></div></div>' +
      '<form id="kgForm" class="formrow"><select class="field" id="kgKind" aria-label="Kind"><option value="wallet">Wallet or contract</option><option value="transaction">Transaction</option><option value="website">Website</option><option value="organisation">Organisation or protocol</option></select><select class="field" id="kgNet" aria-label="Network"></select><input class="field" id="kgRef" required minlength="3" maxlength="300" placeholder="Address, hash, website or name" aria-label="Address, hash, website or name" style="flex:1;min-width:220px"><button class="btn" type="submit">Show links</button></form><div id="kgOut" class="mt" aria-live="polite"></div></div>');
    let ticket = 0;
    const kind = () => $('kgNet').classList.toggle('hidden', !['wallet', 'transaction'].includes($('kgKind').value));
    const fill = () => { if (!$('kgNet').options.length && typeof NETS !== 'undefined' && NETS.length) fillNetworkSelect('kgNet', false); };
    window.addEventListener('amlpro:networks-ready', fill); fill();
    $('kgKind').addEventListener('change', kind);
    $('kgForm').addEventListener('submit', async ev => {
      ev.preventDefault(); fill();
      const mine = ++ticket, k = $('kgKind').value, net = ['wallet', 'transaction'].includes(k) ? `&network=${encodeURIComponent($('kgNet').value)}` : '';
      let html;
      try { html = graphHtml(await api(`/api/v1/intel/knowledge-graph?kind=${encodeURIComponent(k)}&ref=${encodeURIComponent($('kgRef').value.trim())}${net}`)); } catch (err) { html = `<div class="message error">Not loaded, so nothing is known from these records. ${e(err.message)}</div>`; }
      if (mine === ticket) $('kgOut').innerHTML = html;
    });
    $('kgOut').addEventListener('click', ev => {
      const b = ev.target.closest('[data-kg-ref]');
      if (!b) return;
      fill(); $('kgKind').value = b.dataset.kgKind; if (b.dataset.kgNet) $('kgNet').value = b.dataset.kgNet; $('kgRef').value = b.dataset.kgRef; kind(); $('kgForm').requestSubmit();
    });
  });
})();
