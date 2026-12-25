// S10.15.05: other websites on the certificates of a searched site. Public certificate logs only; a lead, never a name.
'use strict';
(function () {
  const e = v => escapeHtml(v == null ? '' : String(v)), SHOWN = 12;

  // Left the site, in the middle its certificates, right the other sites. Drawn only for certificates that are not shared by strangers.
  function picture(d) {
    const sites = d.sites.filter(s => !s.only_with_many).slice(0, SHOWN), certs = d.certificates.filter(c => !c.many_sites && (c.sites || []).some(s => sites.some(x => x.site === s)));
    if (!sites.length) return '';
    const h = Math.max(sites.length, certs.length) * 34 + 20, y = (i, n) => (i + .5) * (h / n), cut = s => s.length > 30 ? s.slice(0, 29) + '…' : s;
    const lines = certs.map((c, i) => `<line x1="196" y1="${h / 2}" x2="270" y2="${y(i, certs.length)}"></line>` +
      c.sites.map(s => sites.findIndex(x => x.site === s)).filter(j => j >= 0).map(j => `<line x1="390" y1="${y(i, certs.length)}" x2="460" y2="${y(j, sites.length)}"></line>`).join('')).join('');
    return `<div class="tablewrap"><svg viewBox="0 0 720 ${h}" width="720" height="${h}" role="img" aria-label="${e(d.site)} shares ${certs.length} certificate(s) with ${sites.length} other site(s); the table lists them">` +
      `<g stroke="currentColor" stroke-opacity=".4">${lines}</g><g fill="currentColor" font-size="13"><text x="190" y="${h / 2 + 4}" text-anchor="end">${e(cut(d.site))}</text>` +
      certs.map((c, i) => `<text x="330" y="${y(i, certs.length) + 4}" text-anchor="middle">since ${e(c.from)}</text>`).join('') +
      sites.map((s, i) => `<text x="466" y="${y(i, sites.length) + 4}">${e(cut(s.site))}</text>`).join('') + '</g></svg></div>';
  }

  function html(d) {
    const read = d.certificates.filter(c => c.names != null);
    const head = `<p><b>${e(d.certificates_read)} of ${e(d.certificates_in_log)}</b> certificates in the log were read${read.length < d.certificates.length ? `; ${e(d.certificates.length - read.length)} did not answer` : ''}.</p>`;
    if (!read.length) return head + '<p class="notice">Nothing can be said, because no certificate could be read. Try again later.</p>';
    if (!d.sites.length) return head + '<p>No other website stands on the certificates that were read. That does not show that the site has no partners.</p>' + notes(d);
    const of = s => d.certificates.filter(c => s.certificates.includes(c.id));
    return head + picture(d) + '<div class="tablewrap">' + table(['Other website', 'Certificates in common', 'What it can mean'], d.sites.slice(0, 50).map(s => [
      `<span class="mono" style="word-break:break-all">${e(s.site)}</span>${s.on_phishing_list ? '<br><b>On the crypto phishing list</b>' : ''}`,
      of(s).map(c => `<a class="link" href="${e(c.url)}" target="_blank" rel="noopener noreferrer">${e(c.from)} to ${e(c.to)}</a>`).join('<br>'),
      s.only_with_many ? `Little: the certificate covers ${e(d.many_sites_from)} or more websites, as a hosting company makes them for customers who do not know each other.`
        : 'A lead: the same person or the same hosting company asked for one certificate for both.'])) + '</div>' +
      (d.sites.length > 50 ? `<p class="hint">${e(d.sites.length - 50)} more are not shown.</p>` : '') + notes(d);
  }
  const notes = d => d.notes.map(n => `<p class="hint">${e(n)}</p>`).join('') + `<p class="hint">Source: ${e(d.source)}, read ${e(String(d.retrieved_at).slice(0, 16).replace('T', ' '))} UTC.</p>`;

  let run = 0;
  function mount(domain) {
    const host = document.getElementById('osCerts');
    if (!host) return;
    const mine = ++run;
    host.insertAdjacentHTML('beforeend', '<button type="button" class="btn secondary" id="osCertLinks">Other sites on these certificates</button><div id="osCertLinksOut" aria-live="polite"></div>');
    const button = document.getElementById('osCertLinks'), out = document.getElementById('osCertLinksOut');
    button.addEventListener('click', async () => {
      button.disabled = true; out.innerHTML = '<p class="hint">Reading the public certificate log. This can take up to two minutes.</p>';
      try { const d = await api('/api/v1/osint/certificate-links?q=' + encodeURIComponent(domain)); if (mine === run) out.innerHTML = html(d); }
      catch (err) { if (mine === run) out.innerHTML = `<div class="message error">${e(err.message)}</div>`; }
      finally { button.disabled = false; }
    });
  }
  globalThis.certLinks = {html, mount};
})();
