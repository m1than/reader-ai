// @trace FR-DIAGRAM-8
// Paste and drop in the built page: no Paste item in the context menu; with a canvas focused, a keyboard paste
// (ControlOrMeta+V and the plain paste with Shift) and paste events carrying each VEC-DIAGRAM-2 scene, a PNG, SVG text
// and HTML with <img> add no element, attach no iframe, open no file chooser, raise no violation and reach no other
// origin; drops of a .excalidraw file, a PNG and a dragged URL add nothing; text pasted into the harness's field
// outside every canvas container arrives there; text typed and pasted into a completion's label field arrives there.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { box, elements, openCase, ORIGIN, ready } from './lib';

const scenes = (JSON.parse(readFileSync(join(__dirname, '..', '..', '..', 'spec/fixtures/WEB-DIAGRAM/scenes.json'), 'utf8')) as { cases: { name: string; scene: unknown; generate?: string }[] }).cases.filter((c) => c.generate === undefined);
const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

test.use({ permissions: ['clipboard-read', 'clipboard-write'] });

test('paste and drop add nothing to a canvas; pastes outside every canvas arrive', async ({ page }) => {
  const cap = await openCase(page, 'completion');
  const key = 'd01-water';
  await ready(page, [key]);
  const chooser: string[] = [];
  page.on('filechooser', () => chooser.push('opened'));
  await page.evaluate(() => {
    const w = window as unknown as { __iframes: number };
    w.__iframes = 0;
    new MutationObserver((ms) => {
      for (const m of ms) for (const n of m.addedNodes) if (n instanceof Element && (n.tagName === 'IFRAME' || n.querySelector('iframe'))) w.__iframes += 1;
    }).observe(document, { subtree: true, childList: true });
  });
  const count = async () => (await elements(page, key)).length;
  const before = await count();
  const target = box(page, key).locator('.excalidraw').first();

  // No Paste item in the context menu.
  const rect = (await box(page, key).boundingBox())!;
  await target.focus();
  await page.mouse.click(rect.x + rect.width - 60, rect.y + rect.height - 100, { button: 'right' });
  await expect(page.locator('.context-menu')).toBeVisible();
  await expect(page.locator('.context-menu').getByText('Paste', { exact: true })).toBeHidden();
  await page.keyboard.press('Escape');

  // Paste events carrying each payload.
  const payloads: { type: string; data: string }[] = [
    ...scenes.map((s) => ({ type: 'text/plain', data: JSON.stringify({ type: 'excalidraw/clipboard', ...(s.scene as object) }) })),
    { type: 'text/plain', data: '<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>' },
    { type: 'text/html', data: '<p>text</p><img src="https://example.invalid/x.png">' },
    { type: 'text/plain', data: 'https://example.invalid/phish' },
    { type: 'image/png', data: PNG },
  ];
  for (const p of payloads) {
    await target.evaluate((el, { type, data }) => {
      const dt = new DataTransfer();
      if (type === 'image/png') dt.items.add(new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], 'x.png', { type }));
      else dt.setData(type, data);
      (el as HTMLElement).focus();
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    }, p);
  }
  // Real keyboard pastes through the clipboard.
  await page.evaluate((s) => navigator.clipboard.writeText(s), JSON.stringify({ type: 'excalidraw/clipboard', elements: [{ id: 'x', type: 'rectangle', x: 0, y: 0, width: 10, height: 10 }] }));
  await target.focus();
  await page.keyboard.press('ControlOrMeta+v');
  await page.keyboard.press('ControlOrMeta+Shift+v');

  // Drops: a .excalidraw file, a PNG and a dragged URL.
  for (const kind of ['excalidraw', 'png', 'url'] as const) {
    await target.evaluate((el, { kind, png }) => {
      const dt = new DataTransfer();
      if (kind === 'excalidraw') dt.items.add(new File([JSON.stringify({ type: 'excalidraw', elements: [{ id: 'd', type: 'rectangle' }] })], 'scene.excalidraw', { type: 'application/json' }));
      if (kind === 'png') dt.items.add(new File([Uint8Array.from(atob(png), (c) => c.charCodeAt(0))], 'x.png', { type: 'image/png' }));
      if (kind === 'url') dt.setData('text/uri-list', 'https://example.invalid/');
      const r = el.getBoundingClientRect();
      const at = { clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, cancelable: true, dataTransfer: dt };
      el.dispatchEvent(new DragEvent('dragover', at));
      el.dispatchEvent(new DragEvent('drop', at));
    }, { kind, png: PNG });
  }
  await page.waitForTimeout(500);
  expect(await count()).toBe(before);
  expect(await page.evaluate(() => (window as unknown as { __iframes: number }).__iframes)).toBe(0);
  expect(chooser).toEqual([]);

  // Outside every canvas container: the harness's field and the completion's label field.
  await page.evaluate(() => navigator.clipboard.writeText('pasted text'));
  const outside = page.getByTestId('outside');
  await outside.focus();
  await page.keyboard.press('ControlOrMeta+v');
  await expect(outside).toHaveValue('pasted text');
  const label = page.getByLabel(/Missing label/);
  await label.fill('Осад');
  await label.focus();
  await page.keyboard.press('End');
  await page.keyboard.press('ControlOrMeta+v');
  await expect(label).toHaveValue('Осадpasted text');
  expect(await count()).toBe(before);

  expect(await cap.violations()).toEqual([]);
  expect(cap.foreign).toEqual([]);
});

test("text pasted into the app's lab editor and tutor box arrives there, beside a diagram", async ({ page }) => {
  // Lesson A1 of the test server carries VEC-DIAGRAM-4's diagram cells beside its lab cell (lab-a1).
  const violations: string[] = [];
  await page.addInitScript(() => {
    const w = window as unknown as { __csp: string[] };
    w.__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => w.__csp.push(`${e.effectiveDirective} ${e.blockedURI}`), true);
  });
  const foreign: string[] = [];
  page.on('request', (r) => {
    if (!r.url().startsWith(ORIGIN) && !r.url().startsWith('data:') && !r.url().startsWith('blob:')) foreign.push(r.url());
  });
  await page.route('**/api/lessons/*/questions', (route) => route.fulfill({ json: { questions: [] } }));
  await page.routeWebSocket(/\/api\/kernel\/sessions\/[^/]+\/channels$/, () => undefined);
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000001');
  await expect(page.locator('[data-cell-id="d01-cache"] [data-diagram-canvas]').first()).toBeVisible({ timeout: 20_000 });
  const clipboard = (text: string) => page.evaluate((t) => navigator.clipboard.writeText(t), text);

  // the lab editor (CodeMirror in a shadow root)
  const content = page.locator('[data-cell-id="lab-a1"] .cm-content');
  await expect(content).toBeVisible({ timeout: 15_000 });
  await content.click();
  await clipboard('pasted into lab');
  await page.keyboard.press('ControlOrMeta+v');
  await expect(content).toContainText('pasted into lab');

  // the tutor box
  await page.locator('.lesson-toolbar').getByRole('button', { name: 'Ask the tutor' }).click();
  const ask = page.getByRole('region', { name: 'Tutor' }).getByLabel('Ask the tutor');
  await expect(ask).toBeFocused();
  await clipboard('pasted into tutor');
  await page.keyboard.press('ControlOrMeta+v');
  await expect(ask).toHaveValue('pasted into tutor');

  violations.push(...(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)));
  expect(violations).toEqual([]);
  expect(foreign).toEqual([]);
});
