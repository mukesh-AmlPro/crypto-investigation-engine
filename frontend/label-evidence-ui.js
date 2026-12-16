// S5.7: expose the provenance and limitations already returned with wallet labels.
'use strict';
(function (root) {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
  const value = (record, key) => typeof record[key] === 'string' && record[key].trim()
    ? escape(record[key]) : 'Not returned by the label record';

  function safeSourceLink(record) {
    const name = typeof record.source === 'string' && record.source.trim()
      ? record.source : 'Source';
    const url = typeof record.source_url === 'string' ? record.source_url : '';
    try {
      const parsed = new URL(url);
      if (parsed.protocol === 'https:' && !parsed.username && !parsed.password) {
        return '<a href="' + escape(parsed.href) + '" target="_blank" rel="noopener noreferrer">' + escape(name) + '</a>';
      }
    } catch (_) { /* unavailable source URL is rendered as text */ }
    return escape(name) + ' · source link unavailable';
  }

  function render(labels) {
    if (!Array.isArray(labels) || !labels.length) {
      return '<p class="hint">No labels. Absence of a label is not evidence of low risk.</p>';
    }
    return labels.filter(record => record && typeof record === 'object' && !Array.isArray(record)).map(record =>
      '<details class="ind"><summary>' + value(record, 'label') + ' · ' +
        value(record, 'classification') + ' · confidence ' + value(record, 'confidence') + '</summary>' +
        '<div class="mt">' +
          '<p><b>Recorded source:</b> ' + safeSourceLink(record) + '</p>' +
          '<p><b>Source publication date:</b> ' + value(record, 'publication_date') + '</p>' +
          '<p><b>Source last verified:</b> ' + value(record, 'source_last_verified') + '</p>' +
          '<p><b>Evidence reference:</b> ' + value(record, 'evidence_reference') + '</p>' +
          '<p><b>Source-reported entity text:</b> ' + value(record, 'entity') + '</p>' +
          '<p><b>Relationship as recorded:</b> ' + value(record, 'relationship') + '</p>' +
          '<p><b>Label record retrieved:</b> ' + value(record, 'retrieved_at') + '</p>' +
          '<p><b>Label record last reviewed:</b> ' + value(record, 'last_reviewed') + '</p>' +
          '<p><b>Stored analyst notes:</b> ' + value(record, 'analyst_notes') + '</p>' +
          '<p class="hint">This label preserves a recorded source or analyst statement. It is not an independent attribution and does not by itself establish ownership, control, or criminal conduct.</p>' +
        '</div></details>'
    ).join('') || '<p class="hint">No displayable label records were returned.</p>';
  }

  root.AMLProLabelEvidence = { render };
})(globalThis);
