// S11.5: authenticated, stored network source-health history. This view never starts live probes.
'use strict';
(function (root) {
  function normalizeHistory(payload) {
    if (!payload || typeof payload !== 'object' || !payload.items || typeof payload.items !== 'object' || Array.isArray(payload.items)) return null;
    const entries = Object.entries(payload.items);
    if (entries.some(([, item]) => !item || typeof item !== 'object' || Array.isArray(item))) return null;
    return entries.map(([network, item]) => ({
      network,
      lastSuccess: typeof item.last_success_at === 'string' && item.last_success_at ? item.last_success_at : null,
      events: Array.isArray(item.events) ? item.events.slice(0, 5) : [],
      sources: item.sources && typeof item.sources === 'object' && !Array.isArray(item.sources) ? item.sources : {}
    }));
  }

  function displayValue(value) {
    if (value === null || value === undefined || value === '') return 'Not recorded';
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return String(value);
    return 'Not recorded';
  }

  function renderHistory(container, networks, documentRef) {
    while (container.firstChild) container.removeChild(container.firstChild);
    if (!networks.length) {
      const empty = documentRef.createElement('p');
      empty.className = 'hint';
      empty.textContent = 'No stored network check history was returned.';
      container.appendChild(empty);
      return;
    }
    networks.forEach(item => {
      // One closed line per network: about 40 networks with every check open made this page 52,000 pixels long (production, 2026-12-25).
      const section = documentRef.createElement('details');
      section.className = 'ind';
      const heading = documentRef.createElement('summary');
      const last = item.events[0];
      heading.textContent = item.network + (last ? ' — ' + displayValue(last.status) + ', ' + displayValue(last.checked_at).slice(0, 16).replace('T', ' ') : ' — no check recorded');
      section.appendChild(heading);
      const success = documentRef.createElement('p');
      success.textContent = 'Last successful LIVE check: ' + displayValue(item.lastSuccess);
      section.appendChild(success);
      if (!item.events.length) {
        const empty = documentRef.createElement('p');
        empty.textContent = 'No network check events recorded in this response.';
        section.appendChild(empty);
      }
      item.events.forEach(event => {
        const row = documentRef.createElement('p');
        const checks = event && event.checks && typeof event.checks === 'object' && !Array.isArray(event.checks)
          ? Object.entries(event.checks).map(([name, status]) => name + ': ' + displayValue(status)).join('; ')
          : 'No capability checks recorded';
        row.textContent = 'Check ' + displayValue(event && event.status) + ' · ' +
          displayValue(event && event.checked_at) + ' · latency ' + displayValue(event && event.latency_ms) +
          ' ms · latest block ' + displayValue(event && event.latest_block) + ' · ' + checks +
          (event && event.error_code ? ' · error code ' + displayValue(event.error_code) : '');
        section.appendChild(row);
      });
      Object.entries(item.sources).forEach(([capability, rows]) => {
        if (!Array.isArray(rows)) return;
        rows.forEach(source => {
          if (!source || typeof source !== 'object') return;
          const row = documentRef.createElement('p');
          const attribution = source.attribution === 'identified' && typeof source.source_name === 'string' && source.source_name
            ? source.source_name
            : 'Source attribution unknown';
          row.textContent = capability + ' source: ' + attribution + ' · ' + displayValue(source.status) +
            ' · checked ' + displayValue(source.checked_at) +
            ' · last success ' + displayValue(source.last_success_at) +
            ' · latency ' + displayValue(source.latency_ms) + ' ms' +
            (source.error_code ? ' · error code ' + displayValue(source.error_code) : '');
          section.appendChild(row);
          (Array.isArray(source.events) ? source.events.slice(0, 5) : []).forEach(event => {
            if (!event || typeof event !== 'object') return;
            const eventRow = documentRef.createElement('p');
            eventRow.textContent = capability + ' source check ' + displayValue(event.status) +
              ' · ' + displayValue(event.checked_at) +
              ' · latency ' + displayValue(event.latency_ms) + ' ms' +
              (event.error_code ? ' · error code ' + displayValue(event.error_code) : '');
            section.appendChild(eventRow);
          });
        });
      });
      container.appendChild(section);
    });
  }

  function makeCard(documentRef) {
    const card = documentRef.createElement('section');
    card.className = 'card ov-panel';
    card.id = 'ovSourceHistoryCard';
    const header = documentRef.createElement('div');
    header.className = 'ov-panel-head';
    const title = documentRef.createElement('h3');
    title.textContent = 'Stored network source-check history';
    const button = documentRef.createElement('button');
    button.type = 'button';
    button.className = 'btn secondary';
    button.id = 'ovSourceHistoryRefresh';
    button.textContent = 'Refresh history';
    header.append(title, button);
    const note = documentRef.createElement('p');
    note.className = 'hint';
    note.textContent = 'Authenticated, bounded health-check records only. This does not run a live probe or establish provider uptime, complete chain-history coverage, or background-job health.';
    const status = documentRef.createElement('p');
    status.id = 'ovSourceHistoryStatus';
    status.className = 'hint';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    status.textContent = 'History has not been loaded.';
    const output = documentRef.createElement('div');
    output.id = 'ovSourceHistoryOutput';
    card.append(header, note, status, output);
    button.addEventListener('click', () => load(card, documentRef));
    return card;
  }

  async function load(card, documentRef) {
    const status = card.querySelector('#ovSourceHistoryStatus');
    const output = card.querySelector('#ovSourceHistoryOutput');
    const button = card.querySelector('#ovSourceHistoryRefresh');
    if (!status || !output || !button || typeof root.api !== 'function') return;
    button.disabled = true;
    status.textContent = 'Loading stored health history…';
    try {
      const payload = await root.api('/api/v1/chains/health/history?limit=5');
      const networks = normalizeHistory(payload);
      if (!networks) {
        status.textContent = 'The health-history response is unavailable or has an unsupported format.';
        renderHistory(output, [], documentRef);
        return;
      }
      renderHistory(output, networks, documentRef);
      status.textContent = 'Showing the latest bounded stored checks returned by the server.';
    } catch (error) {
      const code = error && (error.status || error.status_code);
      status.textContent = code === 401 || code === 403
        ? 'Health history is unavailable for this account.'
        : 'Stored health history could not be loaded. Try again later.';
      while (output.firstChild) output.removeChild(output.firstChild);
    } finally {
      button.disabled = false;
    }
  }

  function mount(documentRef) {
    const page = documentRef.querySelector('section.page[data-page="overview"]');
    const panels = documentRef.getElementById('ovPanels');
    if (!page || !panels || documentRef.getElementById('ovSourceHistoryCard')) return;
    const card = makeCard(documentRef);
    panels.appendChild(card);
    load(card, documentRef);
  }

  if (root.document) {
    root.document.addEventListener('DOMContentLoaded', () => {
      const page = root.document.querySelector('section.page[data-page="overview"]');
      if (!page) return;
      const maybeMount = () => {
        const shell = root.document.getElementById('appShell');
        if (!shell || shell.classList.contains('hidden')) {
          // A later sign-in must not reuse the previous account's stored history.
          root.document.getElementById('ovSourceHistoryCard')?.remove();
          return;
        }
        if (page.classList.contains('active')) mount(root.document);
      };
      new root.MutationObserver(maybeMount).observe(page, { attributes: true, attributeFilter: ['class'] });
      const shell = root.document.getElementById('appShell');
      if (shell) new root.MutationObserver(maybeMount).observe(shell, { attributes: true, attributeFilter: ['class'] });
      maybeMount();
    });
  }
  root.overviewSourceHistory = { normalizeHistory, displayValue, renderHistory, load };
})(globalThis);
