'use strict';
(function () {
  const MAX_BYTES = 128 * 1024;
  const MAX_ADDRESSES = 200; // Same list size as MAX_LIST in screening.js, which sends it in batches.
  const addresses = document.getElementById('scAddrs');
  if (!addresses) return;

  function records(text) {
    const rows = [];
    let row = [], cell = '', quoted = false, closed = false;
    const finishCell = () => { row.push(cell); cell = ''; closed = false; };
    const finishRow = () => {
      finishCell();
      if (row.some(value => value.trim())) rows.push(row);
      row = [];
    };
    for (let i = 0; i < text.length; i++) {
      const char = text[i];
      if (quoted) {
        if (char !== '"') cell += char;
        else if (text[i + 1] === '"') { cell += '"'; i++; }
        else { quoted = false; closed = true; }
      } else if (char === ',') {
        finishCell();
      } else if (char === '\r' || char === '\n') {
        if (char === '\r' && text[i + 1] === '\n') i++;
        finishRow();
      } else if (closed) {
        throw new Error('Unexpected text after a quoted CSV field.');
      } else if (char === '"') {
        if (cell) throw new Error('Unexpected quotation mark in a CSV field.');
        quoted = true;
      } else {
        cell += char;
      }
    }
    if (quoted) throw new Error('The CSV ends inside a quoted field.');
    finishRow();
    return rows;
  }

  function parse(text) {
    const [header, ...rows] = records(text.replace(/^\uFEFF/, ''));
    const columns = (header || []).map(value => value.trim().toLowerCase());
    const column = columns.indexOf('address');
    if (column < 0 || column !== columns.lastIndexOf('address')) {
      throw new Error('The CSV must have exactly one column named address.');
    }
    const values = new Set();
    for (const row of rows) {
      const address = row[column]?.trim();
      if (!address || /[\s,;]/.test(address)) throw new Error('Each address cell must contain one address.');
      values.add(address);
      if (values.size > MAX_ADDRESSES) throw new Error(`Screen up to ${MAX_ADDRESSES} addresses at a time.`);
    }
    if (!values.size) throw new Error('The CSV contains no addresses.');
    return [...values];
  }

  const controls = document.createElement('div');
  controls.className = 'mt';
  controls.innerHTML = `<label class="hint">Import addresses from CSV
    <input class="field" id="scImportFile" type="file" accept=".csv,text/csv" aria-describedby="scImportHint">
  </label>
  <p class="hint" id="scImportHint">Use a column named address. Review the list and choose its network before screening.</p>
  <p class="hint" id="scImportStatus" role="status" aria-live="polite"></p>`;
  addresses.after(controls);
  const input = document.getElementById('scImportFile');
  const status = document.getElementById('scImportStatus');
  let generation = 0;
  input.addEventListener('change', async () => {
    const current = ++generation;
    const file = input.files?.[0];
    if (!file) return;
    status.textContent = 'Reading CSV…';
    try {
      if (file.size > MAX_BYTES) throw new Error('Choose a CSV file no larger than 128 KB.');
      const values = parse(await file.text());
      if (current !== generation) return;
      addresses.value = values.join('\n');
      const noun = values.length === 1 ? 'address' : 'addresses';
      status.textContent = `Imported ${values.length} unique ${noun}. Review the list before screening.`;
    } catch (err) {
      if (current === generation) status.textContent = `Import failed. ${err.message}`;
    } finally {
      if (current === generation) input.value = '';
    }
  });
})();
