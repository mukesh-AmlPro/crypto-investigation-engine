'use strict';
// Draws the made-up chats of picture_text_benchmark.py and reads them with the shipped browser files under the shipped security policy.
// node browser_picture_text.cjs <work.json> <out.json>
const fs = require('node:fs'), http = require('node:http'), path = require('node:path');
const { chromium } = require('playwright');
const root = path.join(__dirname, '../../frontend'), source = fs.readFileSync(path.join(__dirname, '../app/hardening.py'), 'utf8');
const policy = [...source.match(/CONTENT_SECURITY_POLICY = \(([\s\S]*?)\n\)/)[1].matchAll(/"([^"]*)"/g)].map(m => m[1]).join('');
const TYPE = {'.js': 'text/javascript', '.html': 'text/html'};

const server = http.createServer((ask, answer) => {
  const name = path.normalize(ask.url.split('?')[0]).replace(/^\/+/, ''), file = path.join(root, name);
  answer.setHeader('Content-Security-Policy', policy);
  if (!name) { answer.setHeader('Content-Type', 'text/html'); answer.end('<!doctype html><title>x</title><script src="picturetext.js"></script>'); return; }
  if (!file.startsWith(root) || !fs.existsSync(file)) { answer.statusCode = 404; answer.end(); return; }
  answer.setHeader('Content-Type', TYPE[path.extname(file)] || 'application/octet-stream'); fs.createReadStream(file).pipe(answer);
});

async function picture(browser, w) {
  const context = await browser.newContext({viewport: {width: w.width, height: w.height}, deviceScaleFactor: w.pixels}), page = await context.newPage();
  await page.setContent(w.html);
  await page.evaluate(() => document.fonts.ready);
  const direct = w.quality && w.scale === 1, shot = await page.screenshot({fullPage: true, type: direct ? 'jpeg' : 'png', quality: direct ? w.quality : undefined});
  const bytes = w.scale === 1 ? shot : Buffer.from(await page.evaluate(async ([data, scale, quality]) => { // as a messenger does: made smaller and compressed again
    const image = await createImageBitmap(await (await fetch('data:image/png;base64,' + data)).blob()), canvas = document.createElement('canvas');
    canvas.width = Math.round(image.width * scale); canvas.height = Math.round(image.height * scale);
    const pen = canvas.getContext('2d'); pen.imageSmoothingQuality = 'high'; pen.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', quality / 100).split(',')[1];
  }, [shot.toString('base64'), w.scale, w.quality]), 'base64');
  await context.close();
  return bytes;
}

(async () => {
  const work = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')), out = [];
  await new Promise(ok => server.listen(0, '127.0.0.1', ok));
  const browser = await chromium.launch({channel: process.env.AMLPRO_CHROME_CHANNEL || 'chrome'});
  try {
    const page = await browser.newPage(), refused = [];
    page.setDefaultTimeout(0);
    page.on('console', m => { if (/Content Security Policy/i.test(m.text())) refused.push(m.text()); });
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    for (const w of work) {
      const bytes = await picture(browser, w);
      const got = await page.evaluate(async data => {
        const started = performance.now(), {canvas, ...r} = await globalThis.pictureText.read(Uint8Array.from(atob(data), c => c.charCodeAt(0)).buffer, () => {});
        return {...r, width: canvas.width, height: canvas.height, ms: Math.round(performance.now() - started)};
      }, bytes.toString('base64'));
      out.push({id: w.id, bytes: bytes.length, ...got});
    }
    fs.writeFileSync(process.argv[3], JSON.stringify({browser: `Chrome ${browser.version()}`, refused, pictures: out}));
  } finally { await browser.close(); server.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; server.close(); });
