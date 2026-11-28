// Local rendering benchmark: no provider, microphone, camera, or host actions.
// Run: node tests/orb_benchmark.mjs [optional-screenshot-path]
import { chromium } from 'playwright';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { resolve, extname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../interface/web/dist/', import.meta.url));
const server = createServer(async (req, res) => {
  try {
    const name = req.url === '/' ? 'index.html' : req.url.slice(1);
    const path = resolve(root, name);
    if (!path.startsWith(root)) throw new Error('outside assets');
    let data = await readFile(path);
    if (name === 'index.html') data = Buffer.from(data.toString().replace('<script src="qrc:///qtwebchannel/qwebchannel.js"></script>', ''));
    res.setHeader('Content-Type', { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' }[extname(path)] || 'application/octet-stream');
    res.end(data);
  } catch { res.writeHead(404).end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
let browser;
try {
  browser = await chromium.launch({
    executablePath: process.env.VICTOR_TEST_BROWSER || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => {
    window.__measure = { draws: 0, frames: 0, callbackMs: 0 };
    for (const Context of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
      for (const name of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced']) {
        const original = Context?.prototype[name];
        if (!original) continue;
        Context.prototype[name] = function (...args) {
          window.__measure.draws++;
          return original.apply(this, args);
        };
      }
    }
    const raf = window.requestAnimationFrame;
    window.requestAnimationFrame = callback => raf(time => {
      const start = performance.now();
      callback(time);
      window.__measure.frames++;
      window.__measure.callbackMs += performance.now() - start;
    });
    // Stable geometry for comparisons despite randomized decorative particles.
    let seed = 563;
    Math.random = () => ((seed = Math.imul(seed, 1664525) + 1013904223 >>> 0) / 4294967296);
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.waitForFunction(() => !!window.victorOrb);
  await page.waitForTimeout(1500);
  const samples = [];
  for (let i = 0; i < 3; i++) {
    await page.evaluate(() => { window.__measure = { draws: 0, frames: 0, callbackMs: 0 }; });
    await page.waitForTimeout(3000);
    samples.push(await page.evaluate(() => ({ ...window.__measure })));
  }
  if (process.argv[2]) await page.screenshot({ path: process.argv[2] });
  console.log(JSON.stringify({ viewport: '1280x800 @1x', renderer: 'Chrome / SwiftShader', samples, errors }, null, 2));
  if (errors.length || samples.some(s => !s.draws)) process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  await new Promise(resolve => server.close(resolve));
}
