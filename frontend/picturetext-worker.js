// AMLPro S8.20.02: reads the text of one evidence picture inside the investigator's browser. The picture arrives as pixels and is sent nowhere.
// Tesseract runs here as plain JavaScript (no WebAssembly), because the content security policy of the platform refuses WebAssembly.
'use strict';
(function () {
  const HEX = '0123456789abcdefABCDEFx', BECH32 = '023456789abcdefghjklmnpqrstuvwxyz1', BASE58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
  const TEXT = 30, WHITE = 12; // text size that is read best, white edge around a cut-out
  const AGAIN = [[32, 0], [40, 0], [26, .3]]; // later readings of a long code: line height and extra white at both ends

  const grey = (p, count) => { const g = new Uint8Array(count); for (let i = 0, j = 0; i < count; i++, j += 4) g[i] = (p[j] * 299 + p[j + 1] * 587 + p[j + 2] * 114) / 1000; return g; };
  const cubic = t => (t = Math.abs(t)) < 1 ? (1.5 * t - 2.5) * t * t + 1 : t < 2 ? ((-.5 * t + 2.5) * t - 4) * t + 2 : 0;
  function weights(from, to) { // for each new pixel: first old pixel and its weights
    const step = from / to, wide = Math.max(1, step), out = [];
    for (let i = 0; i < to; i++) {
      const mid = (i + .5) * step - .5, first = Math.ceil(mid - 2 * wide), row = [];
      let sum = 0;
      for (let k = first; k <= mid + 2 * wide; k++) { const v = cubic((k - mid) / wide); row.push(v); sum += v; }
      out.push([first, row.map(v => v / sum)]);
    }
    return out;
  }
  function resize(g, w, h, W, H) {
    if (W === w && H === h) return g;
    const across = weights(w, W), down = weights(h, H), half = new Float32Array(W * h), out = new Uint8Array(W * H);
    for (let y = 0; y < h; y++) for (let x = 0; x < W; x++) { const [first, row] = across[x]; let v = 0; for (let k = 0; k < row.length; k++) v += row[k] * g[y * w + Math.min(w - 1, Math.max(0, first + k))]; half[y * W + x] = v; }
    for (let y = 0; y < H; y++) { const [first, row] = down[y]; for (let x = 0; x < W; x++) { let v = 0; for (let k = 0; k < row.length; k++) v += row[k] * half[Math.min(h - 1, Math.max(0, first + k)) * W + x]; out[y * W + x] = Math.max(0, Math.min(255, v + .5)); } }
    return out;
  }
  // Dark letters on white, whatever the colour of the bubble: each small square is compared with its own most common grey.
  function flatten(g, w, h, side = 48) {
    const across = Math.ceil(w / side), out = new Uint8Array(g.length), count = new Uint32Array(32), back = [];
    for (let ty = 0; ty * side < h; ty++) for (let tx = 0; tx < across; tx++) {
      count.fill(0);
      for (let y = ty * side; y < Math.min(h, (ty + 1) * side); y++) for (let x = tx * side; x < Math.min(w, (tx + 1) * side); x++) count[g[y * w + x] >> 3]++;
      back.push(count.indexOf(Math.max(...count)) * 8 + 4);
    }
    for (let y = 0; y < h; y++) for (let x = 0, row = Math.floor(y / side) * across; x < w; x++) out[y * w + x] = 255 - Math.min(255, Math.abs(g[y * w + x] - back[row + Math.floor(x / side)]) * 1.6);
    return out;
  }
  // The first reading sometimes loses the first or last letters of a line. The box grows while there is ink close by, up to the next word.
  function grow(g, w, h, [x, y, bw, bh], from, to) {
    const top = Math.max(0, Math.floor(y)), end = Math.min(h, Math.ceil(y + bh)), count = new Uint32Array(256);
    for (let j = top; j < end; j++) for (let i = Math.floor(x); i < Math.min(w, x + bw); i++) count[g[j * w + i]]++;
    const back = count.indexOf(Math.max(...count)), ink = i => { let most = 0; for (let j = top; j < end; j++) most = Math.max(most, Math.abs(g[j * w + i] - back)); return most > 60; };
    let left = Math.floor(x), right = Math.min(w - 1, Math.ceil(x + bw));
    for (let i = left - 1, gap = 0; i > Math.max(0, from) && gap < bh * .2; i--) if (ink(i)) { left = i; gap = 0; } else gap++;
    for (let i = right + 1, gap = 0; i < Math.min(w, to) && gap < bh * .2; i++) if (ink(i)) { right = i; gap = 0; } else gap++;
    return [left, y, right - left, bh];
  }
  // One word cut out, its own background made white and its letters black, at the asked height.
  function cutOut(g, w, h, [x, y, bw, bh], height, edge) {
    const side = 4 + edge * bh, x0 = Math.max(0, Math.floor(x - side)), y0 = Math.max(0, Math.floor(y - 4)), cw = Math.min(w, Math.ceil(x + bw + side)) - x0, ch = Math.min(h, Math.ceil(y + bh + 4)) - y0;
    const part = new Uint8Array(cw * ch), count = new Uint32Array(256), far = new Uint32Array(256);
    for (let j = 0; j < ch; j++) for (let i = 0; i < cw; i++) count[part[j * cw + i] = g[(y0 + j) * w + x0 + i]]++;
    const back = count.indexOf(Math.max(...count));
    count.forEach((n, v) => { far[Math.abs(v - back)] += n; });
    let ink = 255; for (let seen = 0; ink > 1 && (seen += far[ink]) < cw * ch * .02; ink--);
    for (let i = 0; i < part.length; i++) part[i] = 255 - Math.min(255, Math.abs(part[i] - back) * 255 / ink);
    const W = Math.max(1, Math.round(cw * height / bh)), H = Math.max(1, Math.round(ch * height / bh)), big = resize(part, cw, ch, W, H), out = new Uint8Array((W + 2 * WHITE) * (H + 2 * WHITE)).fill(255);
    for (let j = 0; j < H; j++) out.set(big.subarray(j * W, (j + 1) * W), (j + WHITE) * (W + 2 * WHITE) + WHITE);
    return [out, W + 2 * WHITE, H + 2 * WHITE];
  }

  // The characters that a code of this look can have. Only used for the second reading.
  function alphabet(code) {
    if (/^[0O][xX]/.test(code)) return HEX;
    if (/^[bh][ce][1liI]|^[l1I]tc[1liI]/.test(code)) return BECH32;
    return (code.match(/[0-9a-fOolIiS]/g) || []).length > code.length * .93 ? HEX : BASE58;
  }
  globalThis.pictureTextImage = {alphabet, resize, flatten, grow, cutOut};
  if (typeof importScripts !== 'function') return;
  importScripts('picturetext.js');
  const {merge, runs, linesOf, plain} = globalThis.pictureTextParts;

  self.onmessage = async ({data: {pixels, width, height}}) => {
    const say = (step, done) => postMessage({step, done});
    try {
      say('Starting', 0);
      importScripts('vendor/tesseract/tesseract-core.asm.js');
      let part = p => p;
      const engine = {TesseractProgress: p => say('Reading the text', part(p / 100)), print() {}, printErr() {}};
      const mod = await new Promise(ok => { TesseractCoreASM(engine).then(m => ok({m})); }), t = mod.m; // the engine has its own "then": wrap it, or await never ends
      const data = await fetch('vendor/tesseract/eng-no-words.traineddata');
      if (!data.ok) throw new Error('The letter shapes could not be loaded.');
      t.FS.writeFile('eng.traineddata', new Uint8Array(await data.arrayBuffer()));
      const api = new t.TessBaseAPI();
      if (api.Init(null, 'eng', 1)) throw new Error('The reading program did not start.');
      const load = ([g, w, h]) => { const at = t._malloc(g.length); t.HEAPU8.set(g, at); api.SetImage(at, w, h, 1, w); api.SetSourceResolution(300); t._free(at); };
      const g = grey(pixels, width * height);
      const whole = scale => {
        const W = Math.round(width * scale), H = Math.round(height * scale);
        load([flatten(resize(g, width, height, W, H), W, H), W, H]);
        api.SetPageSegMode(3);
        if (api.Recognize(null)) throw new Error('The picture could not be read.');
        return linesOf(api.GetTSVText(0), scale);
      };
      // A phone is about 24 letters wide. Then the height of the words found says whether that guess was right.
      const most = Math.sqrt(16e6 / (width * height)), first = Math.min(most, height > width * 1.2 ? 24 * TEXT / width : TEXT / (width >= 2000 ? 28 : 14));
      part = p => p * .4;
      let lines = whole(first);
      const tall = lines.flatMap(l => l.words).filter(w => w.text.length > 2 && w.confidence > 40).map(w => w.box[3]).sort((a, b) => a - b), size = tall[tall.length >> 1] / .85 * first;
      if (size && (size < TEXT * .7 || size > TEXT * 1.5)) { part = p => .4 + p * .3; lines = whole(Math.min(most, first * TEXT / size)); }
      const codes = runs(merge(lines)), pieces = codes.flat().length;
      let done = 0;
      api.SetPageSegMode(7);
      for (const run of codes) {
        const letters = alphabet(plain(run.map(p => lines[p.line].words[p.word].text).join('')));
        api.SetVariable('tessedit_char_whitelist', letters);
        for (const p of run) {
          const all = lines[p.line].words, w = all[p.word], before = all[p.word - 1]?.box, after = all[p.word + 1]?.box;
          say('Reading long codes again', .7 + .3 * done++ / pieces);
          w.box = grow(g, width, height, w.box, before ? before[0] + before[2] : 0, after ? after[0] : width);
          const found = AGAIN.map(([size, edge]) => { load(cutOut(g, width, height, w.box, size, edge)); return api.Recognize(null) ? '' : api.GetUTF8Text().replace(/\s/g, ''); });
          w.readings = [...found, plain(w.text)].filter(Boolean);
          w.text = w.readings[0];
        }
      }
      postMessage({lines, runs: codes, version: api.Version(), heap: t.HEAPU8.length});
    } catch (e) { postMessage({error: String(e?.message || e)}); }
  };
})();
