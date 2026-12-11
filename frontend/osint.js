// AMLPro OSINT: domains and URLs (public sources only). Every section shows its source and retrieval time.
'use strict';
(function () {
  const el = id => document.getElementById(id);
  const e = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const day = v => (v ? String(v).slice(0, 10) : '—');
  const STATE = {ok: ['b-ok', 'Retrieved'], unavailable: ['b-warn', 'Source unavailable'], disabled: ['', 'Switched off']};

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
    el('osNote').textContent = r.note || '';
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!el('osForm')) return;
    el('osForm').addEventListener('submit', async ev => {
      ev.preventDefault();
      const m = el('osMsg'), b = el('osGo');
      b.disabled = true; b.textContent = 'Looking up…'; m.className = 'message hidden';
      try { render(await api('/api/v1/osint/domain?q=' + encodeURIComponent(el('osQuery').value.trim()))); }
      catch (err) { m.textContent = err.message; m.className = 'message error'; }
      finally { b.disabled = false; b.textContent = 'Look up'; }
    });
  });
  globalThis.osintUx = {rdapHtml, dnsHtml, certHtml, wbHtml, flagsHtml};
}());
