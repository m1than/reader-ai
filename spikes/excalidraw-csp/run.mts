// Spike excalidraw-csp runner (README: the pre-registered question and pass rule). Serves the Vite build with the
// app's exact CSP read from deploy/Caddyfile (site `localhost`), drives each scenario in Chromium (Playwright), records
// every CSP violation (securitypolicyviolation events in every frame, a Report-Only twin of the same policy with a
// report endpoint, console messages) and every request and WebSocket origin, and writes results/<ts>/result.json
// plus one screenshot per scenario. A positive control (control/, no Excalidraw) proves each capture path fires.
// No network beyond 127.0.0.1: any request to another origin is aborted by a route and counted.
// Usage (after `npm ci && npx vite build`): node run.mts
import { createHash } from 'node:crypto';
import { createReadStream, existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { chromium, type Page } from '@playwright/test';
import { compact } from './compact.mts';

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, '..', '..');
const dist = join(here, 'dist');
const control = join(here, 'control');
const fontsRoot = join(here, 'node_modules/@excalidraw/excalidraw/dist/prod');

// ---- The CSP, exactly as deploy/Caddyfile sends it for the app site (the first site block, `localhost`).
const caddy = readFileSync(join(repo, 'deploy/Caddyfile'), 'utf8');
const site = /\nlocalhost \{([\s\S]*?)\n\}/.exec(caddy)?.[1] ?? '';
const csp = /Content-Security-Policy "([^"]+)"/.exec(site)?.[1];
if (csp === undefined || !csp.startsWith("default-src 'self'; img-src 'self' blob:")) throw new Error('app CSP not found');

// ---- Static server: dist/ for the app, control/ for the positive control, the package's fonts under
// /excalidraw-assets/fonts/, and a CSP report endpoint.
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
  const p = url.pathname;
  const file = p.startsWith('/excalidraw-assets/fonts/')
    ? within(fontsRoot, p.slice('/excalidraw-assets/'.length))
    : p.startsWith('/control/')
      ? within(control, p.slice('/control/'.length) || 'index.html')
      : within(dist, p === '/' ? 'index.html' : p.slice(1));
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
interface ManifestChunk { file: string; imports?: string[]; dynamicImports?: string[]; css?: string[]; isEntry?: boolean; src?: string }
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
// Egress controls: by text (English and the ru-RU strings of the package's locale) and by structure (any language).
const EGRESS_TEXT =
  'collaborat|share|librar|excalidraw\\+|sign ?up|text to diagram|mermaid|web embed|embed|wireframe|generate|export|save to|github|discord|twitter|blog|documentation|youtube' +
  '|взаимодейств|библиотек|в диаграмм|экспорт|сохранить как|документац|блог|поделит|встраив|сгенерир|отправьте';
const EGRESS_SELECTORS = [
  '.default-sidebar-trigger', '.App-toolbar__extra-tools-trigger', '.HelpDialog__header', '.collab-button', '.ttd-dialog',
  '[data-testid="json-export-button"]', '[data-testid="toolbar-image"]', '[data-testid="toolbar-embeddable"]',
  '[data-testid="toolbar-magicframe"]', '.library-menu-browse-button', '.layer-ui__library',
];
// Element links: reported, not gated (README "Out of scope": link creation rests on validateScene).
const LINK_TEXT = '\\blink\\b|ссылк';
interface Hit { tag: string; text: string; href?: string; why: string }
const scan = (page: Page) =>
  page.evaluate(
    ({ egress, link, selectors }) => {
      const re = new RegExp(egress, 'i');
      const reLink = new RegExp(link, 'i');
      // Rendered with a size (run 1: an empty inline label around a display:none trigger has a zero-width client
      // rect); a toolbar radio input is judged by its label.
      const visible = (el: Element) => {
        const box = (el instanceof HTMLInputElement ? (el.closest('label') ?? el) : el) as HTMLElement;
        const r = box.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(box).visibility !== 'hidden';
      };
      const egressHits: { tag: string; text: string; href?: string; why: string }[] = [];
      const linkHits: { tag: string; text: string }[] = [];
      for (const el of Array.from(document.querySelectorAll('a, button, [role=menuitem], [role=option], label, [role=button], li'))) {
        if (!visible(el)) continue;
        const h = el as HTMLElement;
        const text = [h.innerText, h.getAttribute('aria-label'), h.getAttribute('title')].filter(Boolean).join(' | ').trim().slice(0, 120);
        const href = el instanceof HTMLAnchorElement ? el.href : undefined;
        const foreign = href !== undefined && href !== '' && new URL(href, location.href).origin !== location.origin;
        if (foreign) egressHits.push({ tag: el.tagName.toLowerCase(), text, href, why: 'foreign href' });
        else if (re.test(text)) egressHits.push({ tag: el.tagName.toLowerCase(), text, why: 'text' });
        if (reLink.test(text)) linkHits.push({ tag: el.tagName.toLowerCase(), text });
      }
      for (const sel of selectors)
        for (const el of Array.from(document.querySelectorAll(sel)))
          if (visible(el)) egressHits.push({ tag: el.tagName.toLowerCase(), text: sel, why: 'selector' });
      return { egress: egressHits, link: linkHits };
    },
    { egress: EGRESS_TEXT, link: LINK_TEXT, selectors: EGRESS_SELECTORS },
  );

/** Painted canvas: an opaque white background corner, and opaque dark pixels between 500 and half the canvas. */
const staticInk = (page: Page) =>
  page.evaluate(() => {
    const c = document.querySelector('canvas.excalidraw__canvas.static') as HTMLCanvasElement | null;
    const ctx = c?.getContext('2d');
    if (!c || !ctx) return { ink: -1, total: 0, corner: [] as number[] };
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let ink = 0;
    for (let i = 0; i < d.length; i += 4)
      if ((d[i + 3] ?? 0) >= 128 && ((d[i] ?? 255) < 200 || (d[i + 1] ?? 255) < 200 || (d[i + 2] ?? 255) < 200)) ink += 1;
    const k = (5 * c.width + 5) * 4;
    return { ink, total: c.width * c.height, corner: [d[k], d[k + 1], d[k + 2], d[k + 3]].map((v) => v ?? -1) };
  });

type H = { count: () => number; expected: number; graph: () => { nodes: { id: string; label: string }[]; edges: { from: string; to: string }[]; unboundArrows: number; freeTexts: number }; toViewport: (x: number, y: number) => { x: number; y: number }; element: (id: string) => { x: number; y: number; width: number; height: number } | undefined; elements: () => { id: string; type: string }[]; exportPng: () => Promise<number>; exportSvg: (skip: boolean) => Promise<number> };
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

/** Opens a UI state, requires it to be open (else the step throws: VOID), scans it, closes it. */
const state = async (page: Page, c: Ctx, name: string, selector: string, open: () => Promise<void>) => {
  await open();
  await page.waitForTimeout(300);
  const n = await page.locator(selector).count();
  if (n === 0) throw new Error(`state ${name}: ${selector} did not open`);
  const s = await scan(page);
  c.egress[name] = s.egress;
  c.links[name] = s.link;
  // Patched build (README P8(f)): the visible items of a context menu, by label.
  if (name.endsWith('context_menu'))
    c.menus[name] = await page.locator('.context-menu li').evaluateAll((els) =>
      els.filter((e) => (e as HTMLElement).getBoundingClientRect().height > 0).map((e) => (e as HTMLElement).innerText.split('\n')[0]?.trim() ?? ''),
    );
  await page.keyboard.press('Escape');
  await page.waitForTimeout(150);
  // A modal (the help dialog) ignores Escape while the canvas has focus (run 1): close it on its backdrop.
  if ((await page.locator(selector).count()) > 0 && (await page.locator('.Modal__background').count()) > 0) {
    await page.locator('.Modal__background').first().click({ position: { x: 5, y: 5 }, force: true });
    await page.waitForTimeout(150);
  }
  if ((await page.locator(selector).count()) > 0) throw new Error(`state ${name}: ${selector} did not close`);
};

const need = (ok: unknown, what: string) => {
  if (!ok) throw new Error(`read-back: ${what}`);
};

/** A free point on the 1280 × 900 viewport: right of and below every fixture after scrollToContent, clear of the
 * toolbar, the footer and the help button. */
const FREE = { x: 1100, y: 760 } as const;

// ---- Scenarios (gated: part of the pass rule; reported: numbers only). Names match src/Canvas.tsx.
interface Ctx { page: Page; checks: Record<string, unknown>; egress: Record<string, unknown[]>; links: Record<string, unknown[]>; menus: Record<string, string[]> }
interface Scenario { name: string; gated: boolean; control?: true; render: boolean; steps: (c: Ctx) => Promise<void> }
const initialScan = async (c: Ctx) => {
  const s = await scan(c.page);
  c.egress.initial = s.egress;
  c.links.initial = s.link;
};
const SCENARIOS: Scenario[] = [
  {
    name: 'control', gated: false, control: true, render: false,
    steps: async ({ page, checks }) => {
      await page.locator('#cursor').hover();
      await page.mouse.move(5, 5);
      await page.locator('#cursor').hover();
      await page.locator('#open').click();
      await page.waitForFunction(() => document.body.dataset.worker !== undefined, undefined, { timeout: 10_000 });
      checks.worker = await page.evaluate(() => document.body.dataset.worker);
    },
  },
  {
    name: 'view-worked', gated: true, render: true,
    steps: async (c) => {
      const { page } = c;
      await page.mouse.move(640, 450);
      await page.mouse.wheel(0, 200);
      await page.keyboard.down('Control');
      await page.mouse.wheel(0, -100);
      await page.keyboard.up('Control');
      await initialScan(c);
    },
  },
  {
    name: 'view-max-ru', gated: true, render: true,
    steps: async (c) => {
      await c.page.mouse.move(640, 450);
      await c.page.mouse.wheel(0, 200);
      await initialScan(c);
    },
  },
  {
    name: 'edit-draw', gated: true, render: true,
    steps: async (c) => {
      const { page, checks } = c;
      await initialScan(c);
      await page.mouse.click(FREE.x, FREE.y);
      // 1. Arrow from Sets to Functions, bound at both ends.
      await page.keyboard.press('a');
      await drag(page, await center(page, 'dia:synthetic-calculus/sets'), await center(page, 'dia:synthetic-calculus/func'));
      await page.keyboard.press('Escape');
      // 2. A new labelled rectangle.
      await page.keyboard.press('r');
      await drag(page, { x: FREE.x - 200, y: FREE.y - 120 }, { x: FREE.x - 40, y: FREE.y - 60 });
      await page.keyboard.press('Enter');
      await page.keyboard.type('New node');
      await page.keyboard.press('Escape');
      await page.keyboard.press('Escape');
      // 3. Every visible toolbar tool, with the pointer over the canvas (cursors are set per tool).
      const tools = await page.locator('.App-toolbar [data-testid^="toolbar-"]').evaluateAll((els) =>
        els
          .filter((e) => {
            const r = ((e.closest('label') ?? e) as HTMLElement).getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          })
          .map((e) => e.getAttribute('data-testid') as string),
      );
      checks.tools = tools;
      for (const t of tools) {
        await page.locator(`.App-toolbar [data-testid="${t}"]`).first().click({ force: true });
        await page.mouse.move(FREE.x - 300, FREE.y - 300);
        await page.mouse.move(FREE.x - 310, FREE.y - 290);
        await page.waitForTimeout(100);
      }
      await page.keyboard.press('Escape');
      // 4. Free drawing, erasing, a free text, undo and redo.
      await page.keyboard.press('v');
      await page.keyboard.press('p');
      await drag(page, { x: 200, y: 700 }, { x: 320, y: 760 });
      await page.keyboard.press('e');
      await drag(page, { x: 190, y: 690 }, { x: 330, y: 770 });
      // Patched build (reported): freedraw elements left right after the eraser drag (0: the eraser still erases).
      checks.freedraw_after_erase = await page.evaluate(() => (window as unknown as W).__harness.elements().filter((e) => e.type === 'freedraw').length);
      await page.keyboard.press('t');
      await page.mouse.click(500, 780);
      await page.keyboard.type('free note');
      await page.keyboard.press('Escape');
      await page.keyboard.press('v');
      await page.keyboard.press('ControlOrMeta+z');
      await page.keyboard.press('ControlOrMeta+Shift+z');
      // 5. A selected node: the properties panel's stroke colour popover, then the context menu on the selection.
      const sets = await center(page, 'dia:synthetic-calculus/sets');
      await page.mouse.click(sets.x, sets.y);
      await state(page, c, 'selection_colour_popover', '.color-picker-content', async () => {
        await page.locator('.color-picker-container button[aria-haspopup="dialog"]').first().click();
      });
      await state(page, c, 'selection_context_menu', '.context-menu', async () => {
        await page.mouse.click(sets.x, sets.y, { button: 'right' });
      });
      // 6. Main menu, help dialog, canvas context menu. The command palette is not mounted in 0.18.1: both of its
      //    shortcuts are pressed and whether anything opened is recorded.
      await page.mouse.click(FREE.x, FREE.y);
      await state(page, c, 'main_menu', '[data-testid="dropdown-menu"]', async () => {
        await page.getByTestId('main-menu-trigger').click();
      });
      await page.mouse.click(FREE.x, FREE.y);
      await state(page, c, 'help', '.HelpDialog', async () => {
        await page.keyboard.press('?');
      });
      await page.mouse.click(FREE.x, FREE.y);
      await state(page, c, 'canvas_context_menu', '.context-menu', async () => {
        await page.mouse.click(FREE.x, FREE.y, { button: 'right' });
      });
      const palette: Record<string, number> = {};
      for (const key of ['ControlOrMeta+/', 'ControlOrMeta+Shift+p']) {
        await page.mouse.click(FREE.x, FREE.y);
        await page.keyboard.press(key);
        await page.waitForTimeout(300);
        palette[key] = await page.locator('.command-palette-dialog, [role=dialog]').count();
        if (palette[key] > 0) {
          const s = await scan(page);
          c.egress[`palette ${key}`] = s.egress;
          c.links[`palette ${key}`] = s.link;
        }
        await page.keyboard.press('Escape');
      }
      checks.command_palette_dialogs = palette;
      // Read back: the drawn edge and the new node.
      const g = await page.evaluate(() => (window as unknown as W).__harness.graph());
      checks.graph = g;
      checks.drawn_edge = g.edges.some((e) => e.from === 'sets' && e.to === 'func');
      checks.new_node = g.nodes.some((n) => n.label === 'New node');
      need(checks.drawn_edge, 'edge sets → func');
      need(checks.new_node, 'node "New node"');
    },
  },
  {
    name: 'edit-completion-ru', gated: true, render: true,
    steps: async (c) => {
      const { page, checks } = c;
      await initialScan(c);
      await page.mouse.click(FREE.x, FREE.y);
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
      need(checks.filled_label, 'node rain labelled "Осадки"');
      need(checks.drawn_edge, 'edge rain → river');
    },
  },
  {
    name: 'export-png', gated: true, render: true,
    steps: async (c) => {
      await initialScan(c);
      c.checks.png_bytes = await c.page.evaluate(() => (window as unknown as W).__harness.exportPng());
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
      // Which hostile elements survived Excalidraw's restore, and what the DOM holds for them.
      checks.elements_after_restore = await page.evaluate(() => (window as unknown as W).__harness.elements());
      checks.iframes = await page.locator('iframe').count();
      // Added after run 1 (reported scenario): what the iframe is (src, srcdoc, sandbox) and whether its content ran.
      checks.iframe_attrs = await page.locator('iframe').evaluateAll((els) =>
        els.map((f) => ({
          src: f.getAttribute('src'),
          srcdoc_chars: (f.getAttribute('srcdoc') ?? '').length,
          sandbox: f.getAttribute('sandbox'),
          body_text: (() => {
            try {
              return (f as HTMLIFrameElement).contentDocument?.body?.innerText?.slice(0, 80) ?? null;
            } catch {
              return 'cross-origin';
            }
          })(),
        })),
      );
      checks.img_elements = await page.locator('.excalidraw img').count();
      // Hover the linked rectangle: Excalidraw shows its link affordance (not clicked).
      const p = await center(page, 'hostile-link').catch(() => undefined);
      if (p) await page.mouse.move(p.x, p.y);
      await page.waitForTimeout(300);
      checks.link_affordances = await page.locator('.excalidraw-hyperlinkContainer, .excalidraw-link-icon').count();
    },
  },
];

// ---- Run.
interface Csp { directive: string; blocked: string; disposition: string; source: string; line: number; sample: string; frame?: string }
// ---- Patched build (README "Patched build"): the plugin's manifest; the run stops without it or with a row missing.
const PATCH_ROWS = [
  'font-fallback-push', 'font-fallback-const', 'module-img-data', 'eraser-cursor', 'laser-cursor', 'image-preview-cursor',
  'css-data-urls', 'context-menu-library', 'context-menu-copy-svg',
];
const patchManifestPath = join(dist, '.vite/excalidraw-patch.json');
if (!existsSync(patchManifestPath)) throw new Error('patched build: dist/.vite/excalidraw-patch.json missing (not a patched build)');
const patchManifest = JSON.parse(readFileSync(patchManifestPath, 'utf8')) as { version: string; rows: { id: string }[]; assets: string[] };
const unapplied = PATCH_ROWS.filter((id) => !patchManifest.rows.some((r) => r.id === id));
if (unapplied.length > 0 || patchManifest.version !== '0.18.1') throw new Error(`patched build: rows not applied ${unapplied.join(', ')} (version ${patchManifest.version})`);
// P7(c): the built JS and CSS hold no esm.sh and no CSS data: URL in any quote form.
const distScan = () => {
  const files = readdirSync(join(dist, 'assets')).filter((f) => /\.(js|css)$/.test(f));
  const esm = files.filter((f) => readFileSync(join(dist, 'assets', f), 'utf8').includes('esm.sh'));
  const cssData = files.filter((f) => f.endsWith('.css')).flatMap((f) => [...readFileSync(join(dist, 'assets', f), 'utf8').matchAll(/url\(\s*["']?\s*data:/gi)].map(() => f));
  return { files: files.length, esm_sh: esm, css_data_urls: cssData };
};
// The patched run uses the run-3 policy exactly (README "What is fixed").
const RUN3_CSP_SHA256 = '40acdb0e477c51c5cccb5e53b75b2b8a7d364f519b8d36cd4a660b94e08ded54';
if (createHash('sha256').update(csp).digest('hex') !== RUN3_CSP_SHA256) throw new Error('patched build: the CSP differs from run 3');

const reportDoc = (b: unknown): string => {
  const r = (b as { 'csp-report'?: { 'document-uri'?: string } })?.['csp-report'];
  return r?.['document-uri'] ?? '';
};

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
    const requests: { url: string; origin: string; type: string; status?: number; bytes?: number; ctype?: string }[] = [];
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
        row.ctype = resp.headers()['content-type'];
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
    const sockets: string[] = [];
    const onConsole = (m: { text: () => string; type: () => string }) => {
      if (/Content Security Policy|Refused to/i.test(m.text())) consoleCsp.push(`${m.type()}: ${m.text().slice(0, 400)}`);
    };
    page.on('console', onConsole);
    page.on('worker', (w) => w.on('console', onConsole));
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 400)));
    page.on('websocket', (ws) => sockets.push(ws.url()));
    context.on('page', (p) => {
      if (p !== page) p.on('websocket', (ws) => sockets.push(ws.url()));
    });
    const started = Date.now();
    const c: Ctx = { page, checks: {}, egress: {}, links: {}, menus: {} };
    let voidReason: string | undefined;
    try {
      if (sc.control) {
        await page.goto(`${origin}/control/`);
        await page.waitForFunction(() => document.body.dataset.ready === '1', undefined, { timeout: 10_000 });
      } else {
        await page.goto(`${origin}/?scenario=${sc.name}`);
        await page.waitForFunction(() => (window as unknown as W).__harness !== undefined, undefined, { timeout: 20_000 });
        await page.locator('.excalidraw').waitFor({ timeout: 20_000 });
        await page.evaluate(() => document.fonts.ready.then(() => undefined));
        await page.waitForTimeout(1000);
        c.checks.elements = await page.evaluate(() => (window as unknown as W).__harness.count());
        c.checks.expected = await page.evaluate(() => (window as unknown as W).__harness.expected);
        c.checks.canvas = await staticInk(page);
      }
      await sc.steps(c);
      // Patched build (reported): each emitted asset loads as an image (naturalWidth > 0).
      if (!sc.control)
        c.checks.patch_asset_widths = await page.evaluate(
          (urls) =>
            Promise.all(
              urls.map(
                (u) =>
                  new Promise<[string, number]>((resolve) => {
                    const img = new Image();
                    img.onload = () => resolve([u, img.naturalWidth]);
                    img.onerror = () => resolve([u, -1]);
                    img.src = `/${u}`;
                  }),
              ),
            ),
          patchManifest.assets,
        );
      await page.evaluate(() => document.fonts.ready.then(() => undefined));
      c.checks.fonts_loaded = await page.evaluate(() =>
        [...(document.fonts as unknown as Iterable<FontFace>)].filter((f) => f.status === 'loaded').map((f) => f.family),
      );
      c.checks.fonts_failed = await page.evaluate(() =>
        [...(document.fonts as unknown as Iterable<FontFace>)].filter((f) => f.status === 'error').map((f) => f.family),
      );
      await page.screenshot({ path: join(out, `${sc.name}.png`) });
    } catch (e) {
      voidReason = String(e).slice(0, 600);
    }
    await page.waitForTimeout(1500); // let report-only reports arrive
    // Document events from every frame of every page in the context; the main frame must answer.
    const docEvents: Csp[] = [];
    for (const p of context.pages())
      for (const f of p.frames()) {
        try {
          const ev = (await f.evaluate(() => (window as unknown as W).__csp)) as Csp[] | undefined;
          for (const e of ev ?? []) docEvents.push({ ...e, frame: f.url().replace(origin, '') });
        } catch (e) {
          if (p === page && f === page.mainFrame()) throw new Error(`cannot read __csp in ${sc.name}: ${String(e)}`);
        }
      }
    const ended = Date.now();
    await context.close();
    // Endpoint reports: by document-uri (the page carries ?scenario=, the control lives under /control/); a report
    // without either marker (a worker of the app) is attributed by time window.
    const mine = (doc: string) =>
      sc.control ? doc.includes('/control/') : doc.includes(`scenario=${sc.name}`) || (!doc.includes('scenario=') && !doc.includes('/control/'));
    const scReports = reports.filter((r) => mine(reportDoc(r.body)) && (reportDoc(r.body).includes('scenario=') || (r.at >= started && r.at <= ended + 500))).map((r) => r.body);
    const fontReqs = requests.filter((r) => r.type === 'font');
    scenarios.push({
      name: sc.name,
      gated: sc.gated,
      control: sc.control === true,
      void: voidReason ?? null,
      csp_enforced_events: docEvents.filter((e) => e.disposition === 'enforce'),
      csp_report_only_events: docEvents.filter((e) => e.disposition === 'report').length,
      csp_reports_endpoint: scReports,
      console_csp: consoleCsp,
      page_errors: errors,
      foreign_requests: [...new Set([...foreign, ...requests.filter((r) => r.origin !== origin).map((r) => r.url), ...sockets.filter((u) => new URL(u).host !== new URL(origin).host)])],
      fonts: {
        requests: fontReqs.length,
        bytes: fontReqs.reduce((a, r) => a + (r.bytes ?? 0), 0),
        urls: fontReqs.map((r) => r.url),
        not_ok: fontReqs.filter((r) => r.status !== 200 || r.origin !== origin || !(r.ctype ?? '').startsWith('font/')).map((r) => `${r.status} ${r.ctype} ${r.url}`),
      },
      transferred: Object.entries(
        requests.reduce<Record<string, number>>((a, r) => ((a[r.type] = (a[r.type] ?? 0) + (r.bytes ?? 0)), a), {}),
      ).map(([type, bytes]) => ({ type, bytes })),
      requests: requests.length,
      egress_ui: c.egress,
      link_ui: c.links,
      context_menus: c.menus,
      patch_asset_requests: requests.filter((r) => r.url.startsWith('/assets/excalidraw-patch/')).map((r) => ({ url: r.url, origin: r.origin, status: r.status, ctype: r.ctype })),
      checks: c.checks,
    });
  }
  const version = browser.version();
  await browser.close();
  server.close();

  // ---- The pre-registered rule (README "Pass rule"), applied mechanically. FAIL on recorded evidence takes
  // precedence over VOID; VOID needs a thrown step, an unproven detector or a silent endpoint.
  type S = { name: string; gated: boolean; control: boolean; void: string | null; csp_enforced_events: Csp[]; csp_report_only_events: number; csp_reports_endpoint: unknown[]; console_csp: string[]; page_errors: string[]; foreign_requests: string[]; fonts: { requests: number; not_ok: string[] }; egress_ui: Record<string, unknown[]>; context_menus: Record<string, string[]>; patch_asset_requests: { url: string; origin: string; status?: number; ctype?: string }[]; checks: Record<string, unknown> };
  const all = scenarios as unknown as S[];
  const failures: string[] = [];
  const voids: string[] = [];
  // P7(c).
  const scanned = distScan();
  if (scanned.esm_sh.length > 0 || scanned.css_data_urls.length > 0)
    failures.push(`P7(c) dist: esm.sh in ${scanned.esm_sh.join(', ') || '-'}; CSS data: URLs ${scanned.css_data_urls.length}`);
  for (const s of all) {
    // Patched build (README P8(c)): run 3 proved every step of the harness, so a thrown step of an Excalidraw scenario
    // (an unmet read-back included) is a FAIL; only the control's stays VOID.
    if (s.void !== null) (s.control ? voids : failures).push(`${s.name}: ${s.control ? '' : 'P8(c) '}${s.void}`);
    if (s.control) {
      const doc = s.csp_reports_endpoint.filter((b) => reportDoc(b).endsWith('/control/'));
      const worker = s.csp_reports_endpoint.filter((b) => reportDoc(b).endsWith('/control/worker.js'));
      const proof = {
        enforce_events: s.csp_enforced_events.length, endpoint_document: doc.length, endpoint_worker: worker.length,
        console: s.console_csp.length, foreign_aborted: s.foreign_requests.length,
      };
      s.checks.proof = proof;
      s.checks.data_cursor_violation = s.csp_enforced_events.some((e) => e.directive === 'img-src' && e.blocked === 'data');
      if (Object.values(proof).some((n) => n < 1)) voids.push(`control: a capture path did not fire ${JSON.stringify(proof)}`);
      continue;
    }
    if (s.foreign_requests.length > 0) failures.push(`${s.name}: P2 ${s.foreign_requests.length} request(s) to another origin`);
    if (!s.gated) continue;
    if (s.csp_enforced_events.length + s.csp_reports_endpoint.length + s.console_csp.length > 0)
      failures.push(`${s.name}: P1 CSP violations (events ${s.csp_enforced_events.length}, reports ${s.csp_reports_endpoint.length}, console ${s.console_csp.length})`);
    if (s.csp_report_only_events > 0 && s.csp_reports_endpoint.length === 0) voids.push(`${s.name}: report-only events but no endpoint report`);
    const egressCount = Object.values(s.egress_ui).reduce((a, v) => a + v.length, 0);
    if (egressCount > 0) failures.push(`${s.name}: P5 ${egressCount} visible egress control(s)`);
    const c = s.checks;
    const refusedTools = ((c.tools as string[] | undefined) ?? []).filter((t) => /toolbar-(image|embeddable|magicframe)$/.test(t));
    if (refusedTools.length > 0) failures.push(`${s.name}: P5 refused tool(s) visible: ${refusedTools.join(', ')}`);
    // P8(d)-(f).
    if (s.page_errors.length > 0) failures.push(`${s.name}: P8(d) ${s.page_errors.length} page error(s)`);
    const badAssets = s.patch_asset_requests.filter((r) => r.origin !== `http://localhost:${port}` || r.status !== 200 || !/^image\/(svg\+xml|png)/.test(r.ctype ?? ''));
    if (badAssets.length > 0) failures.push(`${s.name}: P8(e) patch asset request(s) not ok: ${badAssets.map((r) => `${r.status} ${r.ctype} ${r.url}`).join(', ')}`);
    const banned = Object.entries(s.context_menus).flatMap(([k, items]) => items.filter((i) => /add to library|copy to clipboard as svg/i.test(i)).map((i) => `${k}: ${i}`));
    if (banned.length > 0) failures.push(`${s.name}: P8(f) ${banned.join('; ')}`);
    if (s.void !== null) continue;
    const fontsFailed = (c.fonts_failed as string[] | undefined) ?? [];
    if (s.fonts.requests === 0 || s.fonts.not_ok.length > 0 || fontsFailed.length > 0)
      failures.push(`${s.name}: P3 fonts (requests ${s.fonts.requests}, not ok ${s.fonts.not_ok.length}, faces failed ${fontsFailed.length})`);
    const cv = c.canvas as { ink: number; total: number; corner: number[] };
    const white = cv.corner.length === 4 && cv.corner.slice(0, 3).every((v) => v >= 250) && cv.corner[3] === 255;
    if (c.elements !== c.expected || !white || !(cv.ink > 500) || !(cv.ink < cv.total / 2))
      failures.push(`${s.name}: P4 render (elements ${String(c.elements)}/${String(c.expected)}, ink ${cv.ink}/${cv.total}, corner ${cv.corner.join(',')})`);
    if (s.name === 'export-png' && !((c.png_bytes as number) > 0)) failures.push(`${s.name}: P4 export (png ${String(c.png_bytes)})`);
  }
  const verdict = failures.length > 0 ? 'FAIL' : voids.length > 0 ? 'VOID' : 'PASS';
  const result = {
    spike: 'excalidraw-csp/patched',
    patch: patchManifest,
    dist_scan: scanned,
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
  // The rule above read the full lists; the file keeps counts by kind with examples (compact.mts).
  writeFileSync(join(out, 'result.json'), `${JSON.stringify(compact(result), null, 2)}\n`);
  console.log(JSON.stringify({ out: out.replace(`${repo}/`, ''), verdict, failures, voids, bundle: { lazy_js_gzip9: result.bundle.lazy_js.gzip9, lazy_css_gzip9: result.bundle.lazy_css.gzip9 } }, null, 2));
};

await main();
