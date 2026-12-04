// AMLPro public website: network status, feature list, investigate entry and the public scam report form.
'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const FEATURES = [
    ['Wallet intelligence', 'Balances, history, counterparties, labels, sanctions screening, behaviour indicators and an investigation assistant.'],
    ['Transaction investigation', 'Parties, transfers, fees, token movements and transaction risk.'],
    ['Graph explorer', 'Interactive fund-flow canvas: expand, filter, annotate, find paths and export.'],
    ['Fund-flow tracing', 'Forward, backward and multi-hop tracing with exposure and a list of investigation gaps.'],
    ['Cross-chain investigation', 'Follows funds across bridges only when bridge-contract evidence links both sides.'],
    ['Address screening', 'Six clear statuses, from official sanctions match to insufficient data. No match never means safe.'],
    ['Risk intelligence', 'Evidence-backed labels with source, classification and review history; OFAC sanctions data kept separate.'],
    ['Wallet history downloads', 'Multi-wallet CSV, Excel and PDF exports with filters and coverage notes.'],
    ['Monitoring and alerts', 'Scheduled checks of watched addresses with sanctions, high-risk, large-transfer and new-counterparty alerts.'],
    ['Cases and evidence', 'Cases with linked wallets, transactions and graphs, typed findings, and an encrypted evidence vault.'],
    ['Investigation reports', 'Wallet and case reports in PDF and JSON with content hashes and stated limitations.'],
    ['Token approvals and scam networks', 'Approval investigation on EVM networks and multi-victim common-destination analysis.'],
  ];
  const SCAM_TYPES = ['investment / pig-butchering', 'phishing / wallet drainer', 'fake exchange or app', 'impersonation', 'romance',
                      'ransomware / extortion', 'address poisoning', 'rug pull', 'other'];

  $('featureGrid').innerHTML = FEATURES.map(([t, d]) => `<div class="card"><h3>${esc(t)}</h3><p class="muted" style="margin:0">${esc(d)}</p></div>`).join('');
  $('rType').innerHTML += SCAM_TYPES.map(t => `<option>${esc(t)}</option>`).join('');

  fetch('/api/v1/public/networks', {credentials: 'omit'}).then(r => r.json()).then(d => {
    $('netStatement').textContent = 'All 23 roadmap networks. ' + d.statement;
    $('netRows').innerHTML = d.items.map(n => {
      const live = n.live_status === 'LIVE' ? 'live' : (n.live_status === 'NOT CHECKED' ? '' : 'partial');
      return `<tr><td><b>${esc(n.name)}</b> <span class="muted">${esc(n.symbol)}</span></td><td>${n.implementation === 'PARTIAL' ? '<span class="tag partial">Limited by design</span>' : '<span class="tag live">Implemented</span>'}</td>` +
        `<td><span class="tag ${live}">${esc(n.live_status)}</span>${n.checked_at ? `<br><span class="muted" style="font-size:12px">${esc(new Date(n.checked_at).toLocaleDateString())}</span>` : ''}</td><td class="muted">${esc(n.limitations || '')}</td></tr>`;
    }).join('');
    $('chainStrip').innerHTML = d.items.map(n => `<span class="chip" title="${esc(n.live_status)}"><i class="${n.live_status === 'LIVE' ? 'live' : (n.live_status === 'NOT CHECKED' ? '' : 'partial')}"></i>${esc(n.name)}</span>`).join('');
    $('rNet').innerHTML += d.items.map(n => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');
  }).catch(() => { $('netRows').innerHTML = '<tr><td colspan="4" class="muted">Network status is unavailable right now.</td></tr>'; });

  document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.toggle('on', x === t));
    document.querySelectorAll('.tabpane').forEach(p => p.classList.toggle('on', p.id === t.dataset.tab));
  }));

  $('searchForm').addEventListener('submit', ev => {
    ev.preventDefault();
    const q = $('q').value.trim();
    if (!q) return;
    try { sessionStorage.setItem('amlpro_pending_search', q); } catch {}
    location.href = '/dashboard/#overview';
  });

  $('reportForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const msg = $('reportMsg'), btn = ev.submitter;
    btn.disabled = true;
    try {
      const r = await fetch('/api/v1/public/scam-reports', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({network: $('rNet').value, address: $('rAddr').value.trim(), tx_hash: $('rTx').value.trim(), scam_type: $('rType').value,
          description: $('rDesc').value, evidence_urls: $('rEvidence').value, amount_lost: $('rAmount').value, contact: $('rContact').value, website: $('rWebsite').value})});
      const d = await r.json().catch(() => ({}));
      msg.hidden = false;
      if (r.ok) {
        msg.className = 'msg ok';
        msg.textContent = `Report received. Reference ${d.reference}. ${d.message || ''}`;
        $('reportForm').reset();
      } else {
        msg.className = 'msg err';
        const det = d.detail;
        msg.textContent = typeof det === 'string' ? det : Array.isArray(det) ? det.map(x => x.msg).join('; ') : 'The report could not be sent.';
      }
    } catch { msg.hidden = false; msg.className = 'msg err'; msg.textContent = 'Could not reach AMLPro. Please try again.'; }
    finally { btn.disabled = false; }
  });
})();
