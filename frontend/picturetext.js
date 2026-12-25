// AMLPro S8.20.02: "Read text in this picture". The picture is read inside this browser (picturetext-worker.js); only the text goes to the platform's
// own server, which checks addresses and hashes. Every reading may be wrong: nothing is added to the case without a person comparing it with the picture.
// The first part is also loaded by the worker.
'use strict';
(function () {
  // ---- which words belong to one long code (address or transaction hash)
  const plain = t => t.replace(/[^0-9A-Za-z]/g, '');
  const starts = t => !/[/@]|\w[.:]\w/.test(t) && plain(t).length >= (/\d/.test(t) ? 10 : 20) && plain(t).length >= t.length * .85;
  const part = t => plain(t).length > 1 && !/[/@:]/.test(t) && (/\d/.test(t) && plain(t).length > 3 || plain(t).length > 9);
  // The words of one code on one line become one word, also where the first reading saw a gap inside it.
  function merge(lines) {
    for (const line of lines) {
      const w = line.words;
      for (let i = 0; i < w.length; i++) {
        if (!starts(w[i].text)) continue;
        const gap = (a, b) => a.box && b.box ? (b.box[0] - a.box[0] - a.box[2]) / b.box[3] : 1;
        const join = (a, b, ok) => a && b && !/[/@:]/.test(a.text + b.text) && plain(a.text) && plain(b.text) && (ok || gap(a, b) < .15);
        let from = i, to = i;
        while (join(w[from - 1], w[from], part(w[from - 1]?.text || '') || /^(0x|[bh6][ce][1li]|ltc1)$/i.test(w[from - 1]?.text))) from--;
        while (join(w[to], w[to + 1], part(w[to + 1]?.text || ''))) to++;
        if (from === to) continue;
        const all = w.slice(from, to + 1), one = {text: all.map(x => x.text).join('')};
        if (all[0].box) {
          const b = all.map(x => x.box), x = Math.min(...b.map(v => v[0])), y = Math.min(...b.map(v => v[1]));
          Object.assign(one, {box: [x, y, Math.max(...b.map(v => v[0] + v[2])) - x, Math.max(...b.map(v => v[1] + v[3])) - y], confidence: Math.min(...all.map(x => x.confidence))});
        }
        w.splice(from, all.length, one);
        i = from;
      }
    }
    return lines;
  }
  // A code that is too long for its line goes on at the start of the next one. The server tries every way of joining the parts.
  function runs(lines) {
    const used = new Set(), out = [];
    const near = (a, b) => !a || !b || (b[1] > a[1] && b[1] - a[1] < 2.6 * Math.max(a[3], b[3]) && b[0] < a[0] + a[2]);
    lines.forEach((line, l) => line.words.forEach((w, i) => {
      if (used.has(w) || !starts(w.text)) return;
      const run = [{line: l, word: i}];
      for (let at = l, last = i; run.length < 4 && last === lines[at].words.length - 1 && near(lines[at].box, lines[at + 1]?.box); at++, last = 0) {
        const n = lines[at + 1]?.words[0];
        if (!n || used.has(n) || /[/@:]/.test(n.text) || !plain(n.text)) break;
        run.push({line: at + 1, word: 0}); used.add(n);
      }
      out.push(run);
    }));
    return out;
  }
  // Tesseract's table of words to lines with a box and a confidence.
  function linesOf(tsv, scale) {
    const out = [], byKey = new Map();
    for (const row of tsv.split('\n')) {
      const c = row.split('\t');
      if (c[0] !== '5' || !(c[11] || '').trim()) continue;
      const key = c.slice(1, 5).join('.'), box = c.slice(6, 10).map(v => v / scale);
      if (!byKey.has(key)) { byKey.set(key, {words: []}); out.push(byKey.get(key)); }
      const text = c[11].trim(), glued = text.match(/^(\w{2,}?)[^0-9A-Za-z]+(\d{1,2}[:.]\d{2})$/), into = glued ? [glued[1], glued[2]] : [text];
      into.forEach((t, i) => { // a time that touches the end of a code is a word of its own
        const share = box[2] / text.length;
        byKey.get(key).words.push({text: t, confidence: +c[10], box: i ? [box[0] + box[2] - share * t.length, box[1], share * t.length, box[3]] : [box[0], box[1], into[1] ? share * t.length : box[2], box[3]]});
      });
    }
    for (const line of out) {
      const b = line.words.map(w => w.box), x = Math.min(...b.map(v => v[0])), y = Math.min(...b.map(v => v[1]));
      line.box = [x, y, Math.max(...b.map(v => v[0] + v[2])) - x, Math.max(...b.map(v => v[1] + v[3])) - y];
    }
    return out;
  }
  // Lines and long codes as the server wants them. A line that a person corrected counts as the person wrote it: the readings of the software are dropped.
  function payload(d) {
    const lines = merge(d.lines.map(l => l.typed === undefined ? {box: l.box, words: l.words.map(w => ({...w}))} : {box: l.box, words: l.typed.split(/\s+/).filter(Boolean).map(text => ({text}))}));
    return {sha256: d.sha256, program: d.program.slice(0, 80), lines: lines.map(l => l.words.map(w => w.text).join(' ').slice(0, 1000)), corrected: d.lines.filter(l => l.typed !== undefined).length,
      runs: runs(lines).slice(0, 300).map(run => run.map(p => { const w = lines[p.line].words[p.word]; return {line: p.line, readings: [...new Set((w.readings || [w.text]).map(t => plain(t).slice(0, 140)).filter(Boolean))].slice(0, 5)}; })).filter(run => run.every(p => p.readings.length))};
  }
  globalThis.pictureTextParts = {plain, merge, runs, linesOf, payload};
  if (typeof document === 'undefined') return;

  const e = s => escapeHtml(s), held = {}, MAX_PIXELS = 24e6, KIND = {'89504e47': 'image/png', ffd8ff: 'image/jpeg', '52494646': 'image/webp'};
  const hex = bytes => [...new Uint8Array(bytes)].map(b => b.toString(16).padStart(2, '0')).join('');
  // docs/benchmarks/picture_text.json; a test compares the two.
  const TESTED = {pictures: 48, addresses: 144, exact: 78, suggested: 46, refused: 20, wrong: 0, codes: 96, codesExact: 77, codesWrong: 12};

  // Pixels of the file, then the worker. `job.stop()` ends the worker at once.
  async function read(bytes, onStep, job = {}) {
    const mark = hex(bytes.slice(0, 4)), type = Object.entries(KIND).find(([k]) => mark.startsWith(k))?.[1];
    if (!type) throw new Error('Only PNG, JPEG and WebP pictures can be read.');
    const image = await createImageBitmap(new Blob([bytes], {type})).catch(() => { throw new Error('This browser could not open the picture.'); }), {width, height} = image;
    if (width * height > MAX_PIXELS) throw new Error(`The picture has ${Math.round(width * height / 1e6)} million pixels; up to ${MAX_PIXELS / 1e6} million can be read. Cut it into parts and upload them.`);
    const canvas = Object.assign(document.createElement('canvas'), {width, height}), pen = canvas.getContext('2d', {willReadFrequently: true});
    pen.fillStyle = '#fff'; pen.fillRect(0, 0, width, height); pen.drawImage(image, 0, 0); image.close();
    const {data} = pen.getImageData(0, 0, width, height);
    if (job.stopped) throw new Error('Stopped.');
    const worker = new Worker('picturetext-worker.js');
    try {
      return await new Promise((ok, no) => {
        job.stop = () => { job.stopped = true; no(new Error('Stopped.')); };
        worker.onerror = () => no(new Error('The reading program could not be started in this browser.'));
        worker.onmessage = ({data: m}) => m.error ? no(new Error(m.error)) : m.lines ? ok({...m, canvas}) : onStep(m.step, m.done);
        worker.postMessage({pixels: data, width, height}, [data.buffer]);
      });
    } finally { worker.terminate(); }
  }

  const sure = l => l.words.length ? Math.round(l.words.reduce((n, w) => n + w.confidence * w.text.length, 0) / l.words.reduce((n, w) => n + w.text.length, 0)) : 0;
  const text = l => l.typed ?? l.words.map(w => w.text).join(' ');
  function linesHtml(d) {
    if (!d.lines.length) return '<p>No text was recognised in this picture. That does not mean that it holds none.</p>';
    return `<div class="pic-two"><div class="pic-picture" data-pic-picture tabindex="0" role="group" aria-label="The picture"><div data-pic-mark hidden></div></div><div class="pic-lines">` +
      d.lines.map((l, i) => `<div><label for="pic-${e(d.id)}-${i}">Line ${i + 1} <span class="tag ${sure(l) < 80 ? 'plan' : ''}">${sure(l)}% sure</span></label><input class="field mono" id="pic-${e(d.id)}-${i}" data-pic-line="${i}" value="${e(text(l))}" autocomplete="off" spellcheck="false"></div>`).join('') +
      '</div></div><p class="hint">"Sure" is what the program says about itself; it can be sure and wrong. Correct the lines where they differ from the picture. Long codes were read several times, larger and with only the characters that such a code can have.</p>' +
      `<div class="formrow"><button class="btn" type="button" data-pic-find="${e(d.id)}">Find wallets, transactions and websites</button><span role="status" data-pic-said></span></div><div data-pic-found></div>`;
  }
  // Groups of four are easier to compare; characters that differ from `other` are marked.
  const code = (value, others = []) => `<span class="mono pic-code">${(value.match(/.{1,4}/g) || []).map((g, n) => `<span>${[...g].map((c, i) => others.length && others.some(o => (o.length === value.length ? o[n * 4 + i] : c) !== c) ? `<mark>${e(c)}</mark>` : e(c)).join('')}</span>`).join('')}</span>`;
  const shown = lines => `<div class="hint">Line${lines.length > 1 ? 's' : ''} ${e(lines.map(n => n + 1).join(' and '))} of the picture</div><div class="pic-cuts" tabindex="0" role="group" aria-label="Part of the picture" data-pic-cuts="${e(lines.join(','))}"></div>`;
  function foundHtml(d) {
    const r = d.result, item = (c, i) => {
      const net = c.kind === 'website' ? '' : c.networks.length === 1 ? `<span>${e(netName(c.networks[0]))}</span>` :
        `<select class="field" data-pic-net="${i}" aria-label="Network of ${e(c.reference)}"><option value="">Choose network</option>${c.networks.map(n => `<option value="${e(n)}">${e(netName(n))}</option>`).join('')}</select>`;
      const state = c.read_as ? `<p><span class="tag plan">Suggestion</span> The software read ${code(c.read_as, [c.reference])}, whose checksum is wrong. Of the spellings with look-alike characters only this one has a valid checksum:</p>${code(c.reference, [c.read_as])}` :
        (c.kind === 'website' ? `<span class="mono pic-code">${e(c.reference)}</span>` : code(c.reference, c.other_readings)) + (c.checksum === 'valid' ? '<p><span class="tag live">Checksum fits</span> The address is spelled as somebody made it.</p>' :
          `<p><span class="tag plan">No checksum</span> ${c.kind === 'website' ? 'Compare each character with the picture.' : 'A mistake cannot be noticed here: compare each character with the picture.'}</p>` +
          (c.other_readings.length ? `<p class="hint">Read again as ${c.other_readings.map(o => c.kind === 'website' ? e(o) : code(o, [c.reference])).join(' and ')}</p>` : ''));
      const look = c.checksum === 'valid' && !c.read_as ? '' : `<label><input type="checkbox" data-pic-same="${i}"> I compared every character with the picture</label>`;
      return `<li><b>${e(c.kind === 'website' ? 'Website' : c.kind === 'wallet' ? 'Wallet' : 'Transaction')}</b>${shown(c.lines)}${state}<div class="formrow">${net}${look}<button class="btn secondary sm" type="button" data-pic-add="${i}">Add to case</button><span role="status" data-pic-added="${i}"></span></div></li>`;
    };
    return `<h4>Found: ${r.candidates.length}</h4>` + (r.candidates.length ? `<ol class="pic-found">${r.candidates.map(item).join('')}</ol>` : '<p>No wallet address, transaction hash or web link fits what was read. A misread one is not found.</p>') +
      (r.not_listed ? `<p class="hint">${e(r.not_listed)} more are not listed.</p>` : '') +
      (r.unclear.length ? `<h4>Not usable as read: ${r.unclear.length}</h4><p>These look like an address or a hash, but fit no format or fail their checksum. Correct the line and search again.</p><ol class="pic-found">` +
        r.unclear.map(u => `<li>${shown(u.lines)}${code(u.readings[0], u.readings.slice(1))}<div><button class="btn secondary sm" type="button" data-pic-go="${e(u.lines[0])}">Correct line ${e(u.lines[0] + 1)}</button></div></li>`).join('') + '</ol>' : '') + `<p class="hint">${e(r.note)}</p>`;
  }
  // Where it goes and what is recorded: the file, its hash, how it was read and who compared it.
  function request(d, c, network, who) {
    const how = c.read_as ? `Read as ${c.read_as}; this look-alike spelling is the only one with a valid checksum.` : c.checksum === 'valid' ? 'Its checksum fits.' : 'This format has no checksum.';
    const note = `Read in evidence picture "${String(d.filename).slice(0, 120)}", line ${c.lines.map(n => n + 1).join(' and ')}. File SHA-256 ${d.sha256}. Text recognised by software in the browser, ${d.program}, confirmed by ${who}. ${how} Line: ${c.lines.map(n => text(d.lines[n])).join(' / ')}`.slice(0, 1000);
    return c.kind === 'website' ? ['evidence', {evidence_type: 'URL', label: `Website read in a picture: ${c.reference}`.slice(0, 180), reference: c.reference, description: note}] : ['links', {kind: c.kind, network, reference: c.reference, note}];
  }
  const share = n => `${Math.round(n * 100)}%`;
  const help = () => `<p class="notice">Read by software, which makes mistakes. The picture stays in this browser and in the evidence store; only the text goes to the AMLPro server, to check addresses. The people in a chat are not listed. Custody records the opening of the file and the reading.</p>` +
    `<p class="hint">Tested on ${TESTED.pictures} made-up chat pictures (no photos of screens, English letters only): of ${TESTED.addresses} addresses with a checksum, ${share(TESTED.exact / TESTED.addresses)} were read exactly, for ${share(TESTED.suggested / TESTED.addresses)} the right spelling was suggested, ${share(TESTED.refused / TESTED.addresses)} were refused or missed, and ${TESTED.wrong} came out wrong unnoticed. ` +
    `Of ${TESTED.codes} hashes, websites and addresses without a checksum, ${share(TESTED.codesExact / TESTED.codes)} were read exactly and ${share(TESTED.codesWrong / TESTED.codes)} were shown with a mistake, so compare those with special care.</p>`;
  globalThis.pictureText = {read, linesHtml, foundHtml, request, help, TESTED};

  function cuts(d, box) { // the part of the picture under each reading
    box.querySelectorAll('[data-pic-cuts]').forEach(at => at.dataset.picCuts.split(',').forEach(n => {
      const l = d.lines[n], [x, y, w, h] = l.box, side = h * .4, c = document.createElement('canvas');
      c.width = Math.round((w + 2 * side) * 2); c.height = Math.round((h + 2 * side) * 2);
      c.setAttribute('role', 'img'); c.setAttribute('aria-label', `Line ${+n + 1} of the picture`); c.style.height = `${Math.max(34, Math.min(56, h + 2 * side))}px`;
      const pen = c.getContext('2d'); pen.imageSmoothingQuality = 'high'; pen.drawImage(d.canvas, x - side, y - side, w + 2 * side, h + 2 * side, 0, 0, c.width, c.height);
      at.append(c);
    }));
  }

  document.addEventListener('DOMContentLoaded', () => {
    const list = $('evidenceFiles');
    if (!list) return;
    const failed = (out, err) => { out.innerHTML = `<div class="message ${err.message === 'Stopped.' ? '' : 'error'}">${e(err.message)}</div>`; };

    async function start(button) {
      const id = button.dataset.picRead, caseId = selectedCaseId, record = globalThis.openCaseRecord?.evidence_files?.find(f => f.id === id), out = button.closest('.formrow').parentElement.querySelector('[data-ev-out]'), job = {stop() { job.stopped = true; }};
      if (!record) return;
      button.disabled = true;
      out.innerHTML = `<section aria-live="off">${help()}<div class="formrow" data-pic-busy><progress max="1" value="0" aria-label="Reading the picture"></progress><span role="status">Opening the file</span><button class="btn secondary sm" type="button">Cancel</button></div><div data-pic-text></div></section>`;
      const busy = out.querySelector('[data-pic-busy]'), bar = busy.querySelector('progress'), said = busy.querySelector('[role=status]');
      busy.querySelector('button').onclick = () => job.stop();
      try {
        const r = await apiRaw(`/api/v1/cases/${encodeURIComponent(caseId)}/evidence/files/${encodeURIComponent(id)}/download`);
        if (!r.ok) throw new Error(errorText(await r.json().catch(() => ({})), r.status));
        const bytes = await r.arrayBuffer();
        if (hex(await crypto.subtle.digest('SHA-256', bytes)) !== record.sha256) throw new Error('The file that arrived does not match its SHA-256 in the evidence record. It was not read.');
        const got = await read(bytes, (step, done) => { bar.value = done; if (said.textContent !== step) said.textContent = step; if (!out.isConnected) job.stop(); }, job);
        const d = held[id] = {...got, id, caseId, sha256: record.sha256, filename: record.original_filename, program: `Tesseract ${got.version} (tesseract.js-core 2.2.0)`}, box = out.querySelector('[data-pic-text]');
        busy.remove();
        box.innerHTML = `<p>${d.lines.length} lines read. SHA-256 checked: <span class="mono" style="word-break:break-all">${e(d.sha256)}</span></p>` + linesHtml(d);
        d.canvas.setAttribute('role', 'img'); d.canvas.setAttribute('aria-label', d.filename);
        box.querySelector('[data-pic-picture]')?.prepend(d.canvas);
        box.querySelector('[data-pic-line]')?.focus({preventScroll: true});
      } catch (err) { failed(out, err); } finally { button.disabled = false; }
    }
    async function find(button) {
      const d = held[button.dataset.picFind], out = button.closest('[data-ev-out]'), said = out.querySelector('[data-pic-said]'), box = out.querySelector('[data-pic-found]');
      button.disabled = true; said.textContent = 'Checking…';
      try {
        d.result = await api(`/api/v1/cases/${encodeURIComponent(d.caseId)}/evidence/files/${encodeURIComponent(d.id)}/picture-text`, {method: 'POST', body: JSON.stringify(payload(d))});
        box.innerHTML = foundHtml(d); cuts(d, box); said.textContent = `${d.result.candidates.length} found, ${d.result.unclear.length} not usable as read.`;
      } catch (err) { box.textContent = ''; said.textContent = err.message; } finally { button.disabled = false; }
    }
    async function add(button) {
      const out = button.closest('[data-ev-out]'), d = held[out.dataset.evOut], i = button.dataset.picAdd, c = d.result.candidates[i], said = out.querySelector(`[data-pic-added="${i}"]`), look = out.querySelector(`[data-pic-same="${i}"]`);
      const network = c.networks.length === 1 ? c.networks[0] : out.querySelector(`[data-pic-net="${i}"]`)?.value;
      if (c.kind !== 'website' && !network) { said.textContent = 'Choose the network first.'; return; }
      if (look && !look.checked) { said.textContent = 'Compare it with the picture first.'; return; }
      button.disabled = true;
      try { const [to, body] = request(d, c, network, signedInUser?.email || 'the signed-in user'); await api(`/api/v1/cases/${encodeURIComponent(d.caseId)}/${to}`, {method: 'POST', body: JSON.stringify(body)}); said.textContent = 'Added.'; }
      catch (err) { button.disabled = false; said.textContent = err.message; }
    }
    list.addEventListener('click', ev => {
      const on = name => ev.target.closest(`[data-pic-${name}]`), go = on('go');
      if (on('read')) start(on('read')); else if (on('find')) find(on('find')); else if (on('add')) add(on('add'));
      else if (go) go.closest('[data-ev-out]').querySelector(`[data-pic-line="${go.dataset.picGo}"]`).focus();
    });
    list.addEventListener('input', ev => {
      const line = ev.target.closest('[data-pic-line]');
      if (line) held[line.closest('[data-ev-out]').dataset.evOut].lines[line.dataset.picLine].typed = line.value;
    });
    list.addEventListener('focusin', ev => { // show where the line stands in the picture
      const line = ev.target.closest('[data-pic-line]'), out = line?.closest('[data-ev-out]'), d = out && held[out.dataset.evOut], mark = out?.querySelector('[data-pic-mark]');
      if (!d || !mark) return;
      const [x, y, w, h] = d.lines[line.dataset.picLine].box, {width, height} = d.canvas, frame = mark.parentElement;
      mark.hidden = false;
      mark.style.cssText = `left:${x / width * 100}%;top:${y / width * d.canvas.clientWidth - 3}px;width:${w / width * 100}%;height:${h / height * d.canvas.clientHeight + 6}px`;
      frame.scrollTop = Math.max(0, y / height * d.canvas.clientHeight - frame.clientHeight / 2);
    });
  });
})();
