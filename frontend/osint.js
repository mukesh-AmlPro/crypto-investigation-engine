// AMLPro OSINT: domains and URLs (public sources only). Every section shows its source and retrieval time.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const day = v => (v ? String(v).slice(0, 10) : '—');
  const STATE = {ok: ['b-ok', 'Retrieved'], unavailable: ['b-warn', 'Source unavailable'], disabled: ['', 'Switched off'], not_configured: ['', 'Needs free key']};

  function kv(rows) {
    return '<div class="kv">' + rows.map(([k, v]) => `<div><small>${e(k)}</small><b>${v}</b></div>`).join('') + '</div>';
  }
  function src(sec) {
    return sec ? `<p class="hint">Source: ${e(sec.source)} · ${e(day(sec.retrieved_at))} ${e(String(sec.retrieved_at || '').slice(11, 16))} UTC</p>` : '';
  }
  function badge(id, sec) {
    const [cls, text] = STATE[(sec || {}).status] || ['', '—'];
    el(id).className = 'badge ' + cls; el(id).textContent = text;
  }
  function list(items) { return items && items.length ? items.map(e).join('<br>') : '—'; }

  function rdapHtml(sec) {
    const d = (sec || {}).data;
    if (!d) return '<p class="hint">No registration data from this source.</p>' + src(sec);
    if (d.note) return `<p class="hint">${e(d.note)}</p>` + src(sec);
    return kv([['Registrar', e(d.registrar || '—')], ['Registered', e(day(d.created))], ['Expires', e(day(d.expires))],
      ['Last changed', e(day(d.updated))], ['Status', list(d.status)], ['Name servers', list(d.nameservers)]]) +
      '<p class="hint">Registrant contact details are not read or stored.</p>' + src(sec);
  }
  function dnsHtml(sec) {
    const d = (sec || {}).data;
    if (!d) return '<p class="hint">No DNS data from this source.</p>' + src(sec);
    return kv(['A', 'AAAA', 'MX', 'NS'].map(t => [t, list(d[t])])) + src(sec);
  }
  function certHtml(sec) {
    const d = (sec || {}).data;
    if (!d) return '<p class="hint">No certificate data from this source.</p>' + src(sec);
    return kv([['Certificates', e(d.certificates)], ['First seen', e(day(d.first_seen))], ['Latest', e(day(d.last_seen))],
      ['Issuers', list(d.issuers)]]) +
      (d.subdomains && d.subdomains.length ? `<details><summary class="hint">${d.subdomains.length} subdomain(s)</summary><p class="mono">${list(d.subdomains)}</p></details>` : '') + src(sec);
  }
  function wbHtml(sec) {
    const d = (sec || {}).data;
    if (!d) return '<p class="hint">No archive data from this source.</p>' + src(sec);
    const ts = d.latest_snapshot ? `${d.latest_snapshot.slice(0, 4)}-${d.latest_snapshot.slice(4, 6)}-${d.latest_snapshot.slice(6, 8)}` : null;
    return kv([['Latest snapshot', e(ts || 'None')]]) +
      (d.snapshot_url ? `<p><a href="${e(d.snapshot_url)}" target="_blank" rel="noopener noreferrer nofollow">Open archived copy</a></p>` : '') + src(sec);
  }
  function sbHtml(sec) {
    if (!sec) return '';
    if (sec.status === 'not_configured') return `<p class="hint">${e(sec.source)}: ${e(sec.hint || 'not configured')}</p>`;
    if (!sec.data) return `<p class="hint">${e(sec.source)}: ${e(STATE[sec.status] ? STATE[sec.status][1] : sec.status)}</p>`;
    const d = sec.data;
    return (d.listed
      ? `<div class="ind on">⚠ Suspected: ${e(d.described.join(', '))}. <a href="${e(d.advisory)}" target="_blank" rel="noopener noreferrer">Advisory provided by Google</a></div>`
      : '<p class="hint">Google Safe Browsing: not on Google\'s lists of unsafe sites.</p>') +
      `<p class="hint">${e(d.note)}</p>` + src(sec);
  }
  function threatHtml(uh, tf) {
    const part = (sec, body) => {
      if (!sec) return '';
      if (sec.status === 'not_configured') return `<p class="hint">${e(sec.source)}: ${e(sec.hint || 'not configured')}</p>`;
      if (!sec.data) return `<p class="hint">${e(sec.source)}: ${e(STATE[sec.status] ? STATE[sec.status][1] : sec.status)}</p>`;
      return body(sec.data) + src(sec);
    };
    return part(uh, d => d.listed
      ? kv([['URLhaus malware URLs', e(d.urls)], ['Online now', e(d.online_now)], ['Threats', list(d.threats)], ['First seen', e(day(d.first_seen))]]) +
        (d.reference ? `<p><a href="${e(d.reference)}" target="_blank" rel="noopener noreferrer">Open on URLhaus</a></p>` : '')
      : '<p class="hint">URLhaus: no malware URLs listed for this host.</p>') +
      part(tf, d => d.listed
        ? kv([['ThreatFox indicators', e(d.indicators)], ['Malware', list(d.malware)], ['Threat types', list(d.threat_types)], ['First seen', e(day(d.first_seen))]])
        : '<p class="hint">ThreatFox: no indicators for this domain.</p>') +
      `<p class="hint">${e((uh || tf || {}).terms_note || '')} Not listed does not mean safe.</p>`;
  }
  function flagsHtml(flags) {
    return flags && flags.length ? flags.map(f => `<div class="ind on">⚠ ${e(f)}</div>`).join('')
      : '<p class="hint">No automatic flags. No flag does not mean the website is safe.</p>';
  }

  function render(r) {
    el('osResult').classList.remove('hidden');
    el('osTitle').textContent = r.domain;
    el('osWhen').textContent = 'Looked up ' + day(r.retrieved_at);
    el('osFlags').innerHTML = flagsHtml(r.flags);
    el('osRdap').innerHTML = rdapHtml(r.rdap); badge('osRdapState', r.rdap);
    el('osDns').innerHTML = dnsHtml(r.dns); badge('osDnsState', r.dns);
    el('osCerts').innerHTML = certHtml(r.certificates); badge('osCertState', r.certificates);
    el('osWb').innerHTML = wbHtml(r.wayback); badge('osWbState', r.wayback);
    if (el('osThreat')) { el('osThreat').innerHTML = sbHtml(r.safebrowsing) + threatHtml(r.urlhaus, r.threatfox); badge('osThreatState', r.safebrowsing); }
    el('osNote').textContent = r.note || '';
  }

  // S10.5: an IP address gets network registration context (operator, range, country), never an identity.
  const isIp = v => /^(\d{1,3}\.){3}\d{1,3}$/.test(v) || (v.includes(':') && /^[0-9a-f:.]+$/i.test(v));
  function ipHtml(sec) {
    const d = sec && sec.data;
    if (!d) return '<p class="hint">' + e(sec && sec.status === 'unavailable' ? 'RDAP was unavailable.' : 'No RDAP record.') + '</p>';
    const row = (k, v) => v ? `<tr><th>${e(k)}</th><td>${e(v)}</td></tr>` : '';
    return '<table>' + row('Network operator', d.network_operator) + row('Network name', d.network_name) + row('Range', (d.range || []).join(' – ')) +
      row('CIDR', (d.cidr || []).join(', ')) + row('Country (registration)', d.country) + row('Abuse contact', d.abuse_contact) +
      row('Registered', d.registered) + '</table>';
  }
  function renderIp(r) {
    el('osResult').classList.remove('hidden');
    el('osTitle').textContent = r.ip;
    el('osWhen').textContent = 'Looked up ' + day(r.rdap.retrieved_at);
    el('osFlags').innerHTML = '';
    el('osRdap').innerHTML = ipHtml(r.rdap); badge('osRdapState', r.rdap);
    ['osDns', 'osCerts', 'osWb'].forEach(id => { el(id).innerHTML = '<p class="hint">Not applicable to an IP address.</p>'; });
    if (el('osThreat')) el('osThreat').innerHTML = '<p class="hint">Not applicable to an IP address.</p>';
    el('osNote').textContent = r.note || '';
  }

  // S10.8: a wallet address gets ThreatFox indicator matches (exact address only), shown as threat-intel evidence.
  const isWallet = v => !v.includes('.') && !v.includes('/') && /^[A-Za-z0-9:]{20,130}$/.test(v);
  function iocHtml(sec) {
    if (!sec || sec.status !== 'ok') return '<p class="hint">' + e(sec && sec.status === 'not_configured' ? sec.hint : 'ThreatFox was unavailable.') + '</p>';
    if (!(sec.data || []).length) return '<p class="hint">ThreatFox lists no indicator for this exact address. That does not mean it is safe.</p>';
    return '<ul>' + sec.data.map(m => `<li>${e(m.malware || 'Unknown malware')} · ${e(m.threat_type)} · ${e(m.ioc_type)} · confidence ${e(m.confidence)} · first seen ${e(m.first_seen)}</li>`).join('') + '</ul>';
  }
  function renderIoc(r) {
    el('osResult').classList.remove('hidden');
    el('osTitle').textContent = r.address;
    el('osWhen').textContent = 'Looked up ' + day(r.threatfox.retrieved_at);
    el('osFlags').innerHTML = '';
    el('osRdap').innerHTML = iocHtml(r.threatfox); badge('osRdapState', r.threatfox);
    ['osDns', 'osCerts', 'osWb'].forEach(id => { el(id).innerHTML = '<p class="hint">Not applicable to a wallet address.</p>'; });
    if (el('osThreat')) el('osThreat').innerHTML = '<p class="hint">See the indicator list above.</p>';
    el('osNote').textContent = r.note || '';
  }

  // Local wording checks based on AMLPro victim guidance in intel/alert_triage.py.
  function reviewOffer(value) {
    const text = value.toLowerCase().replace(/\s+/g, ' ').trim();
    if (!text) return 'Enter a redacted message to review.';
    const context = /\b(?:recover(?:y|ing)?|retriev(?:e|ing)|get back)\b/.test(text)
      && /\b(?:crypto(?:currency)?|bitcoin|btc|eth|usdt|funds|money|assets|tokens|coins|wallet)\b/.test(text);
    const signs = [];
    const claims = text.replace(/\b(?:no|never|without|do not|don't|cannot|can't|not) (?:any |a )?/g, 'negated_');
    if (/\b(?:up[ -]?front|advance) (?:fees?|payment|deposit)\b|\bpay (?:us )?(?:first|in advance|up[ -]?front)\b/.test(claims)) signs.push('advance payment');
    if (/\b(?:send|provide|share|enter|submit) (?:us |me )?(?:your |the )?(?:(?:seed|recovery) phrase|private keys?)\b/.test(claims)) signs.push('request for wallet secrets');
    if (/\bguarantee(?:d|s)?\b/.test(claims)) signs.push('guarantee language');
    if (!context || !signs.length) return 'No matching recovery scam pattern. This does not establish safety.';
    return 'Possible recovery scam indicators in the supplied text include ' + signs.join(', ') +
      '. Review the full context before drawing conclusions. Do not pay upfront or share wallet secrets.';
  }

  document.addEventListener('DOMContentLoaded', () => {
    const offer = el('osOffer');
    if (offer) {
      const result = el('osReviewResult');
      offer.addEventListener('input', () => { result.textContent = ''; });
      el('osReview').addEventListener('click', () => {
        result.textContent = reviewOffer(offer.value);
        offer.value = '';
      });
    }
    if (!el('osForm')) return;
    el('osForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const m = el('osMsg'), b = el('osGo');
      b.disabled = true; b.textContent = 'Looking up…'; m.className = 'message hidden';
      const q = el('osQuery').value.trim();
      try {
        if (isIp(q)) renderIp(await api('/api/v1/osint/ip?q=' + encodeURIComponent(q)));
        else if (isWallet(q)) renderIoc(await api('/api/v1/osint/wallet-ioc?address=' + encodeURIComponent(q)));
        else render(await api('/api/v1/osint/domain?q=' + encodeURIComponent(q)));
      }
      catch (err) { m.textContent = err.message; m.className = 'message error'; }
      finally { b.disabled = false; b.textContent = 'Look up'; }
    });
  });
  globalThis.osintUx = {rdapHtml, dnsHtml, certHtml, wbHtml, flagsHtml, ipHtml, isIp, iocHtml, isWallet};
}());
