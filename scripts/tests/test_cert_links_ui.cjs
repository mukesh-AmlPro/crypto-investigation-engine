'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const {runInNewContext} = require('node:vm');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ctx = {escapeHtml: esc, table: (h, rows) => rows.map(r => r.join('|')).join('\n')};
runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/certlinks.js'), 'utf8'), ctx);
const {html} = ctx.certLinks, bad = '<img src=x>';
const cert = (id, sites, many) => ({id, from: '2026-01-01', to: '2026-04-01', url: 'https://crt.sh/?id=' + id, names: sites ? 5 : null, sites, many_sites: many});
const base = {site: 'shop.com', certificates_in_log: 9, certificates_read: 2, many_sites_from: 10, notes: [bad], source: 'crt.sh', retrieved_at: '2026-12-25T10:00:00Z'};

test('a private pair is a lead, a certificate of a hosting company is not', () => {
  const h = html({...base, certificates: [cert(1, [bad], false), cert(2, ['other.org'], true)],
    sites: [{site: bad, certificates: [1], only_with_many: false, on_phishing_list: true}, {site: 'other.org', certificates: [2], only_with_many: true, on_phishing_list: false}]});
  assert.doesNotMatch(h, /<img/);
  assert.match(h, /2 of 9/); assert.match(h, /On the crypto phishing list/); assert.match(h, /A lead: the same person/); assert.match(h, /Little: the certificate covers 10 or more/);
  assert.equal(h.match(/<text /g).length, 3);  // the site, one certificate and one other site: the shared certificate is not drawn
});
test('unread is not the same as none', () => {
  assert.match(html({...base, certificates_read: 0, certificates: [cert(1, null, null)], sites: []}), /Nothing can be said/);
  assert.match(html({...base, certificates: [cert(1, [], false)], sites: []}), /does not show that the site has no partners/);
});
