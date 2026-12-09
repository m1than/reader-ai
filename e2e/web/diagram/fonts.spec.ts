// @trace FR-DIAGRAM-3 FR-DIAGRAM-4 INV-UI-4
// Fonts and patch assets on a non-SPA path, in the harness build and in the built Storybook: every font and patch
// asset request is same-origin, 200 and of its type, under the build's base + assets/; no FontFace in error; no
// request to another origin for English, Russian and symbol labels, nor for CJK and an emoji typed by the learner; a
// missing asset answers 404, never HTML. The manifests: Storybook's, the harness's and the app's list the 9 rows (the
// app's said `used: false` before ADR-0047 Rework row 6 mounted DiagramView; it is flipped, WEB-DIAGRAM green note).
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { ORIGIN, box, openCase, ready } from './lib';

const web = join(__dirname, '..', '..', '..', 'web');
const manifest = (dir: string) => JSON.parse(readFileSync(join(web, dir, '.vite/excalidraw-patch.json'), 'utf8')) as { used: boolean; rows: unknown[]; fonts: string[]; files: Record<string, string> };

test('the manifests: Storybook, the harness and the app (DiagramView is mounted, row 6) patched with the 9 rows', () => {
  for (const dir of ['storybook-static', 'patch/harness/dist', 'dist']) {
    const m = manifest(dir);
    expect(m.used, dir).toBe(true);
    expect(m.rows, dir).toHaveLength(9);
    expect(m.fonts, dir).toHaveLength(7);
    expect(Object.keys(m.files).sort(), dir).toEqual(['dist/prod/chunk-K2UTITRG.js', 'dist/prod/index.css', 'dist/prod/index.js']);
  }
});

const fontFaces = (page: import('@playwright/test').Page) =>
  page.evaluate(() => [...document.fonts].map((f) => ({ family: f.family, status: f.status })));

for (const name of ['labels-en', 'labels-ru', 'symbols'] as const) {
  test(`harness ${name}: same-origin fonts and patch assets under /__diagram__/assets/, no FontFace error`, async ({ page }) => {
    const cap = await openCase(page, name);
    const key = name === 'labels-en' ? 'spec-draw-en' : name === 'labels-ru' ? 'spec-completion-ru' : 'spec-symbols';
    await ready(page, [key]);
    await page.waitForLoadState('networkidle');
    const assets = cap.requests.filter((r) => /\.(woff2|svg|png)(\?|$)/.test(r.url));
    expect(assets.some((r) => r.url.includes('/fonts/Excalifont/'))).toBe(true);
    for (const r of assets) {
      expect(r.url.startsWith(`${ORIGIN}/__diagram__/assets/`), r.url).toBe(true);
      expect(r.status, r.url).toBe(200);
      expect(r.type, r.url).toMatch(/^(font\/woff2|image\/svg\+xml|image\/png)/);
    }
    expect((await fontFaces(page)).filter((f) => f.status === 'error')).toEqual([]);
    expect(cap.foreign).toEqual([]);
    expect(await cap.violations()).toEqual([]);
    if (name === 'labels-ru') expect(assets.filter((r) => r.url.includes('/fonts/Excalifont/')).length).toBeGreaterThanOrEqual(2);
  });
}

test('CJK and an emoji typed by the learner reach no other origin', async ({ page }) => {
  const cap = await openCase(page, 'draw');
  await ready(page, ['d01-sets']);
  const b = box(page, 'd01-sets');
  await b.scrollIntoViewIfNeeded();
  const rect = await b.boundingBox();
  await b.locator('.excalidraw').first().focus();
  await page.mouse.dblclick((rect?.x ?? 0) + 60, (rect?.y ?? 0) + (rect?.height ?? 0) - 60);
  await page.keyboard.insertText('漢字 🙂');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(500);
  await page.waitForLoadState('networkidle');
  expect(cap.foreign).toEqual([]);
  expect(await cap.violations()).toEqual([]);
  for (const r of cap.requests.filter((x) => x.url.includes('/fonts/'))) expect(r.url.startsWith(`${ORIGIN}/__diagram__/assets/`), r.url).toBe(true);
});

test('Storybook: same-origin fonts and patch assets under /storybook/assets/, no FontFace error, no foreign request', async ({ page }) => {
  const foreign: string[] = [];
  const requests: { url: string; status: number; type: string }[] = [];
  page.on('request', (r) => {
    if (!r.url().startsWith(ORIGIN) && !/^(data|blob):/.test(r.url())) foreign.push(r.url());
  });
  page.on('response', async (r) => requests.push({ url: r.url(), status: r.status(), type: (await r.headerValue('content-type')) ?? '' }));
  for (const id of ['diagram-diagramview--worked', 'diagram-diagramview--completion-russian', 'diagram-diagramview--draw']) {
    await page.goto(`/storybook/iframe.html?id=${id}&viewMode=story`);
    await page.waitForSelector('[data-diagram-canvas] canvas', { timeout: 20_000 });
    await page.evaluate(async () => {
      await document.fonts.ready;
    });
    await page.waitForLoadState('networkidle');
    expect((await fontFaces(page)).filter((f) => f.status === 'error'), id).toEqual([]);
  }
  const assets = requests.filter((r) => /\.(woff2|svg|png)(\?|$)/.test(r.url) && r.url.includes('/excalidraw'));
  expect(assets.some((r) => r.url.includes('/fonts/Excalifont/'))).toBe(true);
  for (const r of assets) {
    expect(r.url.startsWith(`${ORIGIN}/storybook/assets/`), r.url).toBe(true);
    expect(r.status, r.url).toBe(200);
  }
  expect(foreign).toEqual([]);
});

test('a missing file under the asset routes answers 404 and never HTML (INV-UI-4)', async ({ request }) => {
  for (const path of ['/assets/excalidraw/fonts/Excalifont/missing.woff2', '/storybook/assets/excalidraw/fonts/Excalifont/missing.woff2', '/__diagram__/assets/excalidraw/fonts/Excalifont/missing.woff2']) {
    const r = await request.get(path);
    expect(r.status(), path).toBe(404);
    expect(r.headers()['content-type'] ?? '', path).not.toMatch(/text\/html/);
  }
});
