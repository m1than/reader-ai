// Spike excalidraw-csp runner (README: the pre-registered question and pass rule). Serves the Vite build with the
// app's exact CSP read from deploy/Caddyfile (site `localhost`), drives each scenario in Chromium (Playwright), records
// every CSP violation (securitypolicyviolation events, a Report-Only twin of the same policy with a report endpoint,
// console messages) and every request origin, and writes results/<ts>/result.json plus one screenshot per scenario.
// No network beyond 127.0.0.1: any request to another origin is aborted by a route and counted.
// Usage (after `npm ci && npx vite build`): node run.mts
import { createHash } from 'node:crypto';
import { createReadStream, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { chromium, type Page } from '@playwright/test';

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, '..', '..');
const dist = join(here, 'dist');
const fontsRoot = join(here, 'node_modules/@excalidraw/excalidraw/dist/prod');

// ---- The CSP, exactly as deploy/Caddyfile sends it for the app site (the first site block, `localhost`).
const caddy = readFileSync(join(repo, 'deploy/Caddyfile'), 'utf8');
const site = /\nlocalhost \{([\s\S]*?)\n\}/.exec(caddy)?.[1] ?? '';
const csp = /Content-Security-Policy "([^"]+)"/.exec(site)?.[1];
if (csp === undefined || !csp.startsWith("default-src 'self'; img-src 'self' blob:")) throw new Error('app CSP not found');

// ---- Static server: dist/ for the app, the package's fonts under /excalidraw-assets/fonts/, a CSP report endpoint.
const TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.woff2': 'font/woff2', '.png': 'image/png', '.svg': 'image/svg+xml',
};
interface Report { at: number; body: unknown }
const reports: Report[] = [];
const within = (root: string, rel: string): string | undefined => {
  const p = normalize(join(root, rel));
  return p.startsWith(root + sep) && existsSync(p) && statSync(p).isFile() ? p : undefined;
};
const server = createServer((req, res) => {
  const url = new URL(req.url ?? '/', 'http://x');
  if (url.pathname === '/__csp-report' && req.method === 'POST') {
    let body = '';
    req.on('data', (c) => (body += c));
    req.on('end', () => {
      try {
        reports.push({ at: Date.now(), body: JSON.parse(body) });
      } catch {
        reports.push({ at: Date.now(), body });
      }
      res.writeHead(204).end();
    });
    return;
  }
  const file = url.pathname.startsWith('/excalidraw-assets/fonts/')
    ? within(fontsRoot, url.pathname.slice('/excalidraw-assets/'.length))
    : within(dist, url.pathname === '/' ? 'index.html' : url.pathname.slice(1));
  const headers = {
    'content-security-policy': csp,
    // The same policy, report-only, with an endpoint: catches violations in workers, which no document event sees.
    'content-security-policy-report-only': `${csp}; report-uri /__csp-report`,
    'x-content-type-options': 'nosniff',
    'referrer-policy': 'no-referrer',
  };
  if (file === undefined) return void res.writeHead(404, headers).end();
  res.writeHead(200, { ...headers, 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
  createReadStream(file).pipe(res);
});

// ---- Bundle growth: the lazily loaded Canvas chunk and its static imports not shared with the entry (gzip -9).
interface ManifestChunk { file: string; imports?: string[]; dynamicImports?: string[]; css?: string[]; isEntry?: boolean; isDynamicEntry?: boolean; src?: string }
const bundle = () => {
  const m = JSON.parse(readFileSync(join(dist, '.vite/manifest.json'), 'utf8')) as Record<string, ManifestChunk>;
  const closure = (key: string, acc = new Set<string>()): Set<string> => {
    if (acc.has(key)) return acc;
    acc.add(key);
    for (const i of m[key]?.imports ?? []) closure(i, acc);
    return acc;
  };
  const entryKey = Object.keys(m).find((k) => m[k]?.isEntry) as string;
  const lazyKey = Object.keys(m).find((k) => m[k]?.src === 'src/Canvas.tsx') as string;
  const entry = closure(entryKey);
  const lazy = [...closure(lazyKey)].filter((k) => !entry.has(k));
  const size = (file: string) => {
    const b = readFileSync(join(dist, file));
    return { file, raw: b.length, gzip9: gzipSync(b, { level: 9 }).length };
  };
  const sum = (xs: { raw: number; gzip9: number }[]) => ({ raw: xs.reduce((a, x) => a + x.raw, 0), gzip9: xs.reduce((a, x) => a + x.gzip9, 0) });
  const lazyJs = lazy.map((k) => size((m[k] as ManifestChunk).file));
  const lazyCss = [...new Set(lazy.flatMap((k) => m[k]?.css ?? []))].map(size);
  const dyn = [...new Set(lazy.flatMap((k) => m[k]?.dynamicImports ?? []))].filter((k) => !lazy.includes(k) && !entry.has(k));
  const dynJs = [...new Set(dyn.flatMap((k) => [...closure(k)]))].filter((k) => !lazy.includes(k) && !entry.has(k)).map((k) => size((m[k] as ManifestChunk).file));
  return {
    entry_js: sum([...entry].map((k) => size((m[k] as ManifestChunk).file))),
    lazy_js: { ...sum(lazyJs), files: lazyJs },
    lazy_css: { ...sum(lazyCss), files: lazyCss },
    lazy_dynamic_not_loaded_unless_used: { ...sum(dynJs), chunks: dynJs.length },
  };
};

// ---- Measures in the page.
const EGRESS = /collaborat|share|librar|excalidraw\+|sign ?up|text to diagram|mermaid|web embed|embed|wireframe|generate|export|save to|github|discord|twitter|blog|documentation|youtube/i;
const egressUi = (page: Page) =>
  page.evaluate((src) => {
    const re = new RegExp(src, 'i');
    const out: { tag: string; text: string; href?: string }[] = [];
    for (const el of Array.from(document.querySelectorAll('a, button, [role=menuitem], [role=option], label, [role=button]'))) {
      const h = el as HTMLElement;
      if (h.getClientRects().length === 0 || getComputedStyle(h).visibility === 'hidden') continue;
      const text = (h.innerText || h.getAttribute('aria-label') || h.getAttribute('title') || '').trim().slice(0, 80);
      const href = el instanceof HTMLAnchorElement ? el.href : undefined;
      const foreign = href !== undefined && href !== '' && new URL(href, location.href).origin !== location.origin;
      if (foreign || re.test(text)) out.push({ tag: el.tagName.toLowerCase(), text, ...(href ? { href } : {}) });
    }
    return out;
  }, EGRESS.source);

const staticInk = (page: Page) =>
  page.evaluate(() => {
    const c = document.querySelector('canvas.excalidraw__canvas.static') as HTMLCanvasElement | null;
    const ctx = c?.getContext('2d');
    if (!c || !ctx) return -1;
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if ((d[i] ?? 255) < 200 || (d[i + 1] ?? 255) < 200 || (d[i + 2] ?? 255) < 200) n += 1;
    return n;
  });

type H = { count: () => number; expected: number; graph: () => { nodes: { id: string; label: string }[]; edges: { from: string; to: string }[]; unboundArrows: number; freeTexts: number }; toViewport: (x: number, y: number) => { x: number; y: number }; element: (id: string) => { x: number; y: number; width: number; height: number } | undefined; exportPng: () => Promise<number>; exportSvg: (skip: boolean) => Promise<number> };
// The page's globals (src/Canvas.tsx sets __harness; the init script sets __csp). Casts are stripped to plain JS.
type W = { __harness: H; __csp: unknown[] };

const center = async (page: Page, id: string) =>
  page.evaluate((i) => {
    const e = (window as unknown as W).__harness.element(i);
    if (!e) throw new Error(`no element ${i}`);
    return (window as unknown as W).__harness.toViewport(e.x + e.width / 2, e.y + e.height / 2);
  }, id);

const drag = async (page: Page, a: { x: number; y: number }, b: { x: number; y: number }) => {
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move(b.x, b.y, { steps: 12 });
  await page.mouse.up();
};

/** A free point on the 1280 × 900 viewport: right of and below every fixture after scrollToContent, clear of the
 * toolbar, the footer and the help button. */
const FREE = { x: 1100, y: 760 } as const;

// ---- Scenarios (gated: part of the pass rule; reported: numbers only). Names match src/Canvas.tsx.
interface Ctx { page: Page; checks: Record<string, unknown>; egress: Record<string, unknown[]> }
const SCENARIOS: { name: string; gated: boolean; render: boolean; steps: (c: Ctx) => Promise<void> }[] = [
  {
    name: 'view-worked', gated: true, render: true,
    steps: async ({ page, egress }) => {
      await page.mouse.move(640, 450);
      await page.mouse.wheel(0, 200);
      await page.keyboard.down('Control');
      await page.mouse.wheel(0, -100);
      await page.keyboard.up('Control');
      egress.initial = await egressUi(page);
    },
  },
  {
    name: 'view-max-ru', gated: true, render: true,
    steps: async ({ page, egress }) => {
      await page.mouse.move(640, 450);
      await page.mouse.wheel(0, 200);
      egress.initial = await egressUi(page);
    },
  },
  {
    name: 'edit-draw', gated: true, render: true,
    steps: async ({ page, checks, egress }) => {
      egress.initial = await egressUi(page);
      const free = FREE;
      await page.mouse.click(free.x, free.y);
      // 1. Arrow from Sets to Functions, bound at both ends.
      await page.keyboard.press('a');
      await drag(page, await center(page, 'dia:synthetic-calculus/sets'), await center(page, 'dia:synthetic-calculus/func'));
      await page.keyboard.press('Escape');
      // 2. A new labelled rectangle.
      await page.keyboard.press('r');
      await drag(page, { x: free.x - 200, y: free.y - 120 }, { x: free.x - 40, y: free.y - 60 });
      await page.keyboard.press('Enter');
      await page.keyboard.type('New node');
      await page.keyboard.press('Escape');
      await page.keyboard.press('Escape');
      // 3. Every visible toolbar tool, with the pointer over the canvas (cursors are set per tool).
      const tools = await page.locator('.App-toolbar [data-testid^="toolbar-"]').evaluateAll((els) =>
        els.filter((e) => (e as HTMLElement).getClientRects().length > 0 || (e.parentElement?.getClientRects().length ?? 0) > 0).map((e) => e.getAttribute('data-testid') as string),
      );
      checks.tools = tools;
      for (const t of tools) {
        await page.locator(`.App-toolbar [data-testid="${t}"]`).first().click({ force: true });
        await page.mouse.move(free.x - 300, free.y - 300);
        await page.mouse.move(free.x - 310, free.y - 290);
        await page.waitForTimeout(100);
      }
      await page.keyboard.press('Escape');
      // 4. Free drawing, erasing, a free text, undo and redo.
      await page.keyboard.press('v');
      await page.keyboard.press('p');
      await drag(page, { x: 200, y: 700 }, { x: 320, y: 760 });
      await page.keyboard.press('e');
      await drag(page, { x: 190, y: 690 }, { x: 330, y: 770 });
      await page.keyboard.press('t');
      await page.mouse.click(500, 780);
      await page.keyboard.type('free note');
      await page.keyboard.press('Escape');
      await page.keyboard.press('v');
      await page.keyboard.press('ControlOrMeta+z');
      await page.keyboard.press('ControlOrMeta+Shift+z');
      // 5. Menus and dialogs: main menu, help, command palette, context menu.
      await page.getByTestId('main-menu-trigger').click();
      egress.main_menu = await egressUi(page);
      await page.keyboard.press('Escape');
      await page.mouse.click(free.x, free.y);
      await page.keyboard.press('?');
      await page.waitForTimeout(300);
      egress.help = await egressUi(page);
      checks.help_open = await page.locator('.HelpDialog').count();
      await page.keyboard.press('Escape');
      await page.mouse.click(free.x, free.y);
      await page.keyboard.press('ControlOrMeta+/');
      await page.waitForTimeout(300);
      egress.command_palette = await egressUi(page);
      checks.command_palette_open = await page.locator('.command-palette-dialog').count();
      await page.keyboard.press('Escape');
      await page.mouse.click(free.x, free.y, { button: 'right' });
      await page.waitForTimeout(200);
      egress.context_menu = await egressUi(page);
      await page.keyboard.press('Escape');
      // Read back: the drawn edge and the new node.
      const g = await page.evaluate(() => (window as unknown as W).__harness.graph());
      checks.graph = g;
      checks.drawn_edge = g.edges.some((e) => e.from === 'sets' && e.to === 'func');
      checks.new_node = g.nodes.some((n) => n.label === 'New node');
    },
  },
  {
    name: 'edit-completion-ru', gated: true, render: true,
    steps: async ({ page, checks, egress }) => {
      egress.initial = await egressUi(page);
      const free = FREE;
      await page.mouse.click(free.x, free.y);
      // Fill the blank node: double-click edits its bound text.
      const rain = await center(page, 'dia:synthetic-water/rain');
      await page.mouse.dblclick(rain.x, rain.y);
      await page.keyboard.press('ControlOrMeta+a');
      await page.keyboard.type('Осадки');
      await page.keyboard.press('Escape');
      await page.keyboard.press('Escape');
      // Draw the blanked edge rain → river.
      await page.keyboard.press('a');
      await drag(page, await center(page, 'dia:synthetic-water/rain'), await center(page, 'dia:synthetic-water/river'));
      await page.keyboard.press('Escape');
      const g = await page.evaluate(() => (window as unknown as W).__harness.graph());
      checks.graph = g;
      checks.filled_label = g.nodes.some((n) => n.id === 'rain' && n.label === 'Осадки');
      checks.drawn_edge = g.edges.some((e) => e.from === 'rain' && e.to === 'river');
    },
  },
  {
    name: 'export-png', gated: true, render: true,
    steps: async ({ page, checks }) => {
      checks.png_bytes = await page.evaluate(() => (window as unknown as W).__harness.exportPng());
    },
  },
  {
    name: 'export-svg', gated: false, render: true,
    steps: async ({ page, checks }) => {
      checks.svg_chars = await page.evaluate(() => (window as unknown as W).__harness.exportSvg(false));
    },
  },
  {
    name: 'export-svg-nofonts', gated: false, render: true,
    steps: async ({ page, checks }) => {
      checks.svg_chars = await page.evaluate(() => (window as unknown as W).__harness.exportSvg(true));
    },
  },
  {
    name: 'hostile-raw', gated: false, render: false,
    steps: async ({ page, checks }) => {
      await page.waitForTimeout(1500);
      checks.elements_kept = await page.evaluate(() => (window as unknown as W).__harness.count());
      checks.iframes = await page.locator('iframe').count();
    },
  },
];

// ---- Run.
const main = async () => {
  await new Promise<void>((r) => server.listen(0, '127.0.0.1', r));
  const port = (server.address() as AddressInfo).port;
  // `localhost` as in the app (the CSP's 'self' is this origin).
  const origin = `http://localhost:${port}`;
  const ts = new Date().toISOString().replace(/[:.]/g, '-');
  const out = join(here, 'results', ts);
  mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const scenarios: Record<string, unknown>[] = [];
  for (const sc of SCENARIOS) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const requests: { url: string; origin: string; type: string; status?: number; bytes?: number }[] = [];
    const foreign: string[] = [];
    await context.route('**/*', (route) => {
      const u = route.request().url();
      if (new URL(u).origin === origin) return route.continue();
      foreign.push(u);
      return route.abort();
    });
    context.on('request', (r) => {
      const u = new URL(r.url());
      if (u.protocol === 'data:' || u.protocol === 'blob:') return;
      requests.push({ url: r.url().replace(origin, ''), origin: u.origin, type: r.resourceType() });
    });
    context.on('requestfinished', async (r) => {
      const resp = await r.response();
      const row = requests.find((q) => q.url === r.url().replace(origin, '') && q.status === undefined);
      if (row && resp) {
        row.status = resp.status();
        row.bytes = (await r.sizes()).responseBodySize;
      }
    });
    context.on('requestfailed', (r) => {
      const row = requests.find((q) => q.url === r.url().replace(origin, '') && q.status === undefined);
      if (row) row.status = -1;
    });
    await context.addInitScript(() => {
      const w = window as unknown as { __csp: unknown[] };
      w.__csp = [];
      document.addEventListener('securitypolicyviolation', (e) =>
        w.__csp.push({ directive: e.effectiveDirective, blocked: e.blockedURI, disposition: e.disposition, source: e.sourceFile, line: e.lineNumber, sample: e.sample }),
      );
    });
    const page = await context.newPage();
    const consoleCsp: string[] = [];
    const errors: string[] = [];
    page.on('console', (m) => {
      if (/Content Security Policy|Refused to/i.test(m.text())) consoleCsp.push(`${m.type()}: ${m.text().slice(0, 400)}`);
    });
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 400)));
    const started = Date.now();
    const checks: Record<string, unknown> = {};
    const egress: Record<string, unknown[]> = {};
    let voidReason: string | undefined;
    try {
      await page.goto(`${origin}/?scenario=${sc.name}`);
      await page.waitForFunction(() => (window as unknown as W).__harness !== undefined, undefined, { timeout: 20_000 });
      await page.locator('.excalidraw').waitFor({ timeout: 20_000 });
      await page.evaluate(() => document.fonts.ready.then(() => undefined));
      await page.waitForTimeout(1000);
      checks.elements = await page.evaluate(() => (window as unknown as W).__harness.count());
      checks.expected = await page.evaluate(() => (window as unknown as W).__harness.expected);
      checks.ink_px = await staticInk(page);
      await sc.steps({ page, checks, egress });
      await page.evaluate(() => document.fonts.ready.then(() => undefined));
      checks.fonts_loaded = await page.evaluate(() =>
        [...(document.fonts as unknown as Iterable<FontFace>)].filter((f) => f.status === 'loaded').map((f) => f.family),
      );
      checks.fonts_failed = await page.evaluate(() =>
        [...(document.fonts as unknown as Iterable<FontFace>)].filter((f) => f.status === 'error').map((f) => f.family),
      );
      await page.screenshot({ path: join(out, `${sc.name}.png`) });
    } catch (e) {
      voidReason = String(e).slice(0, 600);
    }
    await page.waitForTimeout(1500); // let report-only reports arrive
    const docEvents = (await page.evaluate(() => (window as unknown as W).__csp).catch(() => [])) as { disposition: string }[];
    const ended = Date.now();
    await context.close();
    const scReports = reports.filter((r) => r.at >= started && r.at <= ended + 500).map((r) => r.body);
    const fontReqs = requests.filter((r) => r.url.startsWith('/excalidraw-assets/fonts/'));
    scenarios.push({
      name: sc.name,
      gated: sc.gated,
      void: voidReason ?? null,
      csp_enforced_events: docEvents.filter((e) => e.disposition === 'enforce'),
      csp_report_only_events: docEvents.filter((e) => e.disposition === 'report').length,
      csp_reports_endpoint: scReports,
      console_csp: consoleCsp,
      page_errors: errors,
      foreign_requests: [...new Set([...foreign, ...requests.filter((r) => r.origin !== origin).map((r) => r.url)])],
      fonts: { requests: fontReqs.length, bytes: fontReqs.reduce((a, r) => a + (r.bytes ?? 0), 0), not_ok: fontReqs.filter((r) => r.status !== 200).map((r) => `${r.status} ${r.url}`) },
      transferred: Object.entries(
        requests.reduce<Record<string, number>>((a, r) => ((a[r.type] = (a[r.type] ?? 0) + (r.bytes ?? 0)), a), {}),
      ).map(([type, bytes]) => ({ type, bytes })),
      requests: requests.length,
      egress_ui: egress,
      checks,
    });
  }
  const version = browser.version();
  await browser.close();
  server.close();

  // ---- The pre-registered rule (README "Pass rule"), applied mechanically.
  type S = { name: string; gated: boolean; void: string | null; csp_enforced_events: unknown[]; csp_reports_endpoint: unknown[]; console_csp: string[]; foreign_requests: string[]; fonts: { requests: number; not_ok: string[] }; egress_ui: Record<string, unknown[]>; checks: Record<string, unknown> };
  const all = scenarios as unknown as S[];
  const failures: string[] = [];
  const voids = all.filter((s) => s.gated && s.void !== null).map((s) => `${s.name}: ${s.void}`);
  for (const s of all) {
    if (s.foreign_requests.length > 0) failures.push(`${s.name}: P2 ${s.foreign_requests.length} request(s) to another origin`);
    if (!s.gated || s.void !== null) continue;
    if (s.csp_enforced_events.length + s.csp_reports_endpoint.length + s.console_csp.length > 0)
      failures.push(`${s.name}: P1 CSP violations (events ${s.csp_enforced_events.length}, reports ${s.csp_reports_endpoint.length}, console ${s.console_csp.length})`);
    if (s.fonts.requests === 0 || s.fonts.not_ok.length > 0) failures.push(`${s.name}: P3 fonts (requests ${s.fonts.requests}, not ok ${s.fonts.not_ok.length})`);
    const c = s.checks;
    if (c.elements !== c.expected || !((c.ink_px as number) > 500)) failures.push(`${s.name}: P4 render (elements ${String(c.elements)}/${String(c.expected)}, ink ${String(c.ink_px)})`);
    if (s.name === 'edit-draw' && !(c.drawn_edge && c.new_node)) failures.push(`${s.name}: P4 read-back (edge ${String(c.drawn_edge)}, node ${String(c.new_node)})`);
    if (s.name === 'edit-completion-ru' && !(c.filled_label && c.drawn_edge)) failures.push(`${s.name}: P4 read-back (label ${String(c.filled_label)}, edge ${String(c.drawn_edge)})`);
    if (s.name === 'export-png' && !((c.png_bytes as number) > 0)) failures.push(`${s.name}: P4 export (png ${String(c.png_bytes)})`);
    if (s.name === 'edit-draw' && !(c.help_open === 1 && c.command_palette_open === 1)) failures.push(`${s.name}: P5 the help dialog or command palette did not open (help ${String(c.help_open)}, palette ${String(c.command_palette_open)})`);
    const refusedTools = ((c.tools as string[] | undefined) ?? []).filter((t) => /toolbar-(image|embeddable|magicframe)$/.test(t));
    if (refusedTools.length > 0) failures.push(`${s.name}: P5 refused tool(s) visible: ${refusedTools.join(', ')}`);
    const egressCount = Object.values(s.egress_ui).reduce((a, v) => a + v.length, 0);
    if (egressCount > 0) failures.push(`${s.name}: P5 ${egressCount} visible egress control(s)`);
  }
  const verdict = voids.length > 0 ? 'VOID' : failures.length === 0 ? 'PASS' : 'FAIL';
  const result = {
    spike: 'excalidraw-csp',
    date: new Date().toISOString(),
    verdict,
    failures,
    voids,
    csp,
    csp_sha256: createHash('sha256').update(csp).digest('hex'),
    chromium: version,
    node: process.version,
    packages: Object.fromEntries(
      ['@excalidraw/excalidraw', 'react', 'react-dom', 'vite', '@playwright/test'].map((p) => [p, (JSON.parse(readFileSync(join(here, 'node_modules', p, 'package.json'), 'utf8')) as { version: string }).version]),
    ),
    bundle: bundle(),
    scenarios,
  };
  writeFileSync(join(out, 'result.json'), `${JSON.stringify(result, null, 2)}\n`);
  console.log(JSON.stringify({ out: out.replace(`${repo}/`, ''), verdict, failures, voids, bundle: { lazy_js_gzip9: result.bundle.lazy_js.gzip9, lazy_css_gzip9: result.bundle.lazy_css.gzip9 } }, null, 2));
};

await main();
