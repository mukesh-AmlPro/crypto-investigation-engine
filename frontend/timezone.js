// AMLPro display time zone (S12.21 global follow-up: time-zone setting shared across the eight tools). Every time the workspace shows
// through fmtTime carries its zone, so a screenshot or a copied line says which clock it uses: "2027-01-02 16:11:30 UTC" or, on this
// device's clock, "2027-01-02 21:41:30 UTC+05:30". The header button switches between the device's time zone (the default, as before)
// and UTC. The choice is remembered in this browser only; it changes no stored time, export, report or evidence record, which keep the
// server's UTC timestamps. Times already on screen are rewritten in place when the zone changes.
'use strict';
(function (root) {
  const KEY = 'amlpro_time_zone', ZONES = ['local', 'utc'], MAX_SHOWN = 4000;
  const store = {get() { try { return root.localStorage.getItem(KEY); } catch { return null; } },
                 set(v) { try { root.localStorage.setItem(KEY, v); } catch {} }};
  let zone = ZONES.includes(store.get()) ? store.get() : 'local';
  const shown = new Map(); // text shown on screen -> original value, so the text can be rewritten when the zone changes

  const two = n => String(n).padStart(2, '0');
  function offsetLabel(minutesEast) {
    if (!minutesEast) return 'UTC';
    const a = Math.abs(minutesEast);
    return `UTC${minutesEast < 0 ? '-' : '+'}${two(Math.floor(a / 60))}:${two(a % 60)}`;
  }
  // Pure: formats one value in the given zone; returns null when the value is not a time.
  function formatIn(value, which) {
    if (value === null || value === undefined || value === '') return null;
    // A calendar date without a time has no zone; converting it would move it to the day before west of UTC.
    if (typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value)) return value;
    const d = value instanceof Date ? value : new Date(value);
    if (Number.isNaN(d.getTime())) return null;
    if (which === 'utc') {
      return `${d.getUTCFullYear()}-${two(d.getUTCMonth() + 1)}-${two(d.getUTCDate())} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}:${two(d.getUTCSeconds())} UTC`;
    }
    return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())} ` +
      offsetLabel(-d.getTimezoneOffset());
  }
  function formatWhen(value) {
    if (value === null || value === undefined || value === '') return '—';
    const text = formatIn(value, zone);
    if (text === null) return String(value); // not a readable time: show what the server sent rather than "Invalid Date"
    if (text !== value && !shown.has(text)) {
      if (shown.size >= MAX_SHOWN) shown.delete(shown.keys().next().value);
      shown.set(text, value);
    }
    return text;
  }
  function deviceZoneName() {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'this device'; } catch { return 'this device'; }
  }
  // Pure: rewrites every formatted time in a text for the new zone; returns the text unchanged when none is in it.
  function retime(text, toZone) {
    if (!text || !shown.size) return text;
    let out = text;
    for (const [old, value] of shown) {
      if (out.includes(old)) { const now = formatIn(value, toZone); if (now && now !== old) out = out.split(old).join(now); }
    }
    return out;
  }
  function rewriteScreen(toZone) {
    const doc = root.document;
    if (!doc || !doc.body || typeof doc.createTreeWalker !== 'function') return 0;
    const walker = doc.createTreeWalker(doc.body, 4 /* NodeFilter.SHOW_TEXT */);
    let changed = 0;
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const before = n.nodeValue, after = retime(before, toZone);
      if (after !== before) { n.nodeValue = after; changed++; }
    }
    return changed;
  }
  function label(b) {
    if (!b) return;
    const utc = zone === 'utc';
    b.textContent = utc ? 'UTC' : 'Local';
    b.setAttribute('aria-pressed', String(utc));
    b.title = utc ? `Times in UTC. Switch to this device's time zone (${deviceZoneName()})` : `Times in this device's time zone (${deviceZoneName()}). Switch to UTC`;
  }
  function setZone(next) {
    if (!ZONES.includes(next) || next === zone) return false;
    const previous = new Map(shown);
    rewriteScreen(next);
    zone = next; store.set(next);
    // The rewritten texts are the current ones now; keep the originals so a second switch finds them.
    shown.clear();
    for (const value of previous.values()) formatWhen(value);
    label(root.document && root.document.getElementById('timeZoneToggle'));
    try { root.document.dispatchEvent(new root.CustomEvent('amlpro:timezone', {detail: {zone: next}})); } catch {}
    return true;
  }

  root.amlproTime = {format: formatWhen, formatIn, offsetLabel, retime, setZone, zone: () => zone, deviceZoneName};
  if (root.document && typeof root.document.addEventListener === 'function') {
    root.document.addEventListener('DOMContentLoaded', () => {
      const top = root.document.querySelector('header.top .topright');
      if (!top) return;
      top.insertAdjacentHTML('afterbegin', '<button class="btn secondary" type="button" id="timeZoneToggle" style="padding:8px 11px" aria-label="Time zone of shown times">Local</button>');
      const b = root.document.getElementById('timeZoneToggle');
      label(b);
      b?.addEventListener('click', () => setZone(zone === 'utc' ? 'local' : 'utc'));
    });
  }
})(typeof window !== 'undefined' ? window : globalThis);
