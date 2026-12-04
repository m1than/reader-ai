// Spike excalidraw-csp, diagnostic probe (after run 1; not part of the pass rule): where the esm.sh font requests
// come from and whether any leaves the browser. Serves dist/ with the app CSP (no route, no report-only twin), wraps
// the FontFace constructor to log each face's src, and counts CDP Network.loadingFailed by blockedReason and
// responses from esm.sh. Usage (after run.sh built dist/): node probes/fonts.mjs
import { createReadStream, existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const spike = join(dirname(fileURLToPath(import.meta.url)), '..');
const site = /\nlocalhost \{([\s\S]*?)\n\}/.exec(readFileSync(join(spike, '../../deploy/Caddyfile'), 'utf8'))?.[1] ?? '';
const csp = /Content-Security-Policy "([^"]+)"/.exec(site)?.[1];
if (!csp) throw new Error('app CSP not found');
const T = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2' };
const srv = createServer((q, r) => {
  const p = new URL(q.url ?? '/', 'http://x').pathname;
  const f = p.startsWith('/excalidraw-assets/')
    ? join(spike, 'node_modules/@excalidraw/excalidraw/dist/prod', p.slice('/excalidraw-assets/'.length))
    : join(spike, 'dist', p === '/' ? 'index.html' : p);
  if (!f.startsWith(spike) || !existsSync(f) || !statSync(f).isFile()) return void r.writeHead(404).end();
  r.writeHead(200, { 'content-type': T[extname(f)] ?? 'application/octet-stream', 'content-security-policy': csp });
  createReadStream(f).pipe(r);
}).listen(0, '127.0.0.1');
await new Promise((r) => srv.on('listening', r));
const origin = `http://localhost:${srv.address().port}`;
const browser = await chromium.launch();
const page = await browser.newPage();
await page.addInitScript(() => {
  const F = window.FontFace;
  window.__srcs = [];
  window.FontFace = function (family, src, d) {
    window.__srcs.push(`${family} ${String(src)}`);
    return new F(family, src, d);
  };
  window.FontFace.prototype = F.prototype;
});
const cdp = await page.context().newCDPSession(page);
await cdp.send('Network.enable');
const urls = new Map();
const initiators = new Set();
const failed = {};
let esmResponses = 0;
cdp.on('Network.requestWillBeSent', (e) => {
  urls.set(e.requestId, e.request.url);
  if (e.request.url.includes('esm.sh')) initiators.add(`${e.initiator.type} ${e.initiator.url ?? ''}`.replace(origin, ''));
});
cdp.on('Network.loadingFailed', (e) => {
  const k = `${(urls.get(e.requestId) ?? '').includes('esm.sh') ? 'esm.sh' : 'other'} blockedReason=${e.blockedReason ?? ''}`;
  failed[k] = (failed[k] ?? 0) + 1;
});
cdp.on('Network.responseReceived', (e) => {
  if (e.response.url.includes('esm.sh')) esmResponses += 1;
});
await page.goto(`${origin}/?scenario=view-worked`);
await page.waitForTimeout(4000);
const faces = await page.evaluate(() => ({
  constructed: window.__srcs.length,
  self_first: window.__srcs.filter((s) => /url\(http:\/\/localhost:\d+\/excalidraw-assets\/[^)]*\)[^,]*, url\(https:\/\/esm\.sh\//.test(s)).length,
  example: window.__srcs[0],
  document_fonts: [...document.fonts].length,
  loaded: [...document.fonts].filter((f) => f.status === 'loaded').map((f) => f.family),
}));
console.log(JSON.stringify({ chromium: browser.version(), faces, esm_initiators: [...initiators], loading_failed: failed, esm_responses: esmResponses }, null, 2));
await browser.close();
srv.close();
